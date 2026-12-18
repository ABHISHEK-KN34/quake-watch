"""Offline checks. No test opens the installed database or uses the real reader."""

import datetime as dt
import gzip
import json
import socket
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pipeline import Engine, localday


class Checks(unittest.TestCase):
    def setUp(self):
        guard = patch.object(
            socket, "getaddrinfo", side_effect=AssertionError("no DNS in tests")
        )
        guard.start()
        self.addCleanup(guard.stop)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "isolated.db"
        self.t = dt.datetime(2026, 3, 12, 10, 0).timestamp()
        self.calls = 0
        self.payload = None
        self.open()

    def open(self):
        self.e = Engine(self.path, lambda: self.t, self.reader)
        self.addCleanup(self.e.db.close)

    def reader(self):
        self.calls += 1
        if isinstance(self.payload, Exception):
            raise self.payload
        return self.payload or self.fixture()

    def event(self, e="us-demo", mag=4.2, update=-30, lat=35.6, kind="earthquake"):
        return dict(
            id=e,
            type="Feature",
            geometry=dict(type="Point", coordinates=[-117.1, lat, 8.4]),
            properties=dict(
                type=kind,
                time=int((self.t - 600) * 1000),
                updated=int((self.t + update) * 1000),
                mag=mag,
                place="Synthetic test near Ridgecrest",
            ),
        )

    def fixture(self, *events):
        return json.dumps(
            dict(
                type="FeatureCollection",
                metadata=dict(generated=int(self.t * 1000)),
                features=list(events) or [self.event()],
            )
        ).encode()

    def choose(self, action):
        self.assertTrue(self.e.decide(action, localday(self.t)))

    def test_no_approval_even_manual(self):
        for choice in ("pending", "asked", "skipped", "later", "stopped"):
            if choice != "pending":
                self.choose(choice)
            self.assertFalse(self.e.poll())
            self.assertFalse(self.e.poll(True))
        self.assertEqual(self.calls, 0)

    def test_prompt_once_later_restart(self):
        self.choose("asked")
        self.open()
        self.assertEqual(self.e.choice(), "asked")
        self.choose("later")
        self.t += 899
        self.assertEqual(self.e.choice(), "later")
        self.t += 1
        self.assertEqual(self.e.choice(), "pending")
        self.choose("skipped")
        self.open()
        self.assertEqual(self.e.choice(), "skipped")
        self.t += 86400
        self.assertEqual(self.e.choice(), "pending")
        self.assertFalse(self.e.poll())
        self.assertEqual(self.calls, 0)

    def test_interval_restart_stop(self):
        self.choose("approved")
        self.assertTrue(self.e.poll())
        self.open()
        self.t += 59
        self.assertFalse(self.e.poll())
        self.t += 1
        self.assertTrue(self.e.poll())
        self.choose("stopped")
        self.open()
        self.t += 180
        self.assertFalse(self.e.poll(True))
        self.assertEqual(self.calls, 2)

    def test_midnight_resume(self):
        self.t = dt.datetime(2026, 3, 12, 23, 59, 59).timestamp()
        day = localday(self.t)
        self.choose("approved")
        self.e.poll()
        self.t += 1
        self.assertEqual(self.e.choice(), "pending")
        self.assertFalse(self.e.decide("approved", day))
        self.assertFalse(self.e.poll(True))
        self.assertEqual(self.calls, 1)
        self.choose("approved")
        self.t += 36 * 3600
        self.open()
        self.assertFalse(self.e.poll())
        self.assertEqual(self.calls, 1)

    def test_inflight_expiry_and_revocation(self):
        def late():
            self.t += 86400
            return self.fixture()

        self.choose("approved")
        self.e.reader = late
        self.assertFalse(self.e.poll())
        self.assertFalse(self.e.snapshot()[0])

        def stopped():
            self.choose("stopped")
            return self.fixture()

        self.choose("approved")
        self.e.reader = stopped
        self.assertFalse(self.e.poll())
        self.assertFalse(self.e.snapshot()[0])
        self.assertEqual(
            self.e.db.execute("select count(*) from bronze").fetchone()[0], 0
        )

    def test_layers_dedup_edits_removal(self):
        self.choose("approved")
        self.payload = self.fixture(
            self.event(mag=5.3),
            self.event(mag=2, update=-50),
            self.event("other", lat=120),
            self.event("blast", kind="quarry blast"),
            self.event("unknown", None),
        )
        self.assertTrue(self.e.poll())
        self.assertEqual(
            gzip.decompress(
                self.e.db.execute("select raw_gzip from bronze").fetchone()[0]
            ),
            self.payload,
        )
        rows, stats, m = self.e.snapshot()
        self.assertEqual(len(rows), 2)
        self.assertEqual(sum(r["events"] for r in stats), 2)
        self.assertEqual((m["invalid"], m["other"], m["duplicates"]), ("1", "1", "1"))
        self.assertEqual([r["mag"] for r in rows if r["id"] == "us-demo"], [5.3])
        self.t += 60
        self.payload = self.fixture(self.event(mag=4.9))
        self.e.poll()
        self.assertEqual(len(self.e.snapshot()[0]), 1)
        self.assertEqual(self.e.snapshot()[1][0]["peak"], 4.9)
        self.t += 60
        self.payload = self.fixture(self.event(mag=1, update=-240))
        self.e.poll()
        self.assertEqual(self.e.snapshot()[1][0]["peak"], 4.9)

    def test_error_then_retry(self):
        self.choose("approved")
        self.e.poll()
        original = self.e.get("success")
        for invalid in (
            TimeoutError("test timeout"),
            b"bad json",
            self.fixture(self.event(lat=102)),
        ):
            self.t += 60
            self.payload = invalid
            self.assertFalse(self.e.poll())
            self.assertTrue(self.e.get("error"))
            self.assertEqual(original, self.e.get("success"))
            self.assertEqual(len(self.e.snapshot()[0]), 1)
        self.t += 60
        self.payload = None
        self.assertTrue(self.e.poll())
        self.assertFalse(self.e.get("error"))

    def test_active_use_after_sleep_and_later(self):
        from unittest.mock import Mock

        import watch

        stub = Mock()
        stub.e = self.e
        stub.dialog = None
        stub.signal = 0
        stub.prompt.side_effect = lambda: self.choose("asked")
        with (
            patch.object(watch.time, "time", lambda: self.t),
            patch.object(watch, "active", return_value=False) as user,
            patch.object(
                watch.ct.windll.kernel32, "WaitForSingleObject", return_value=258
            ),
        ):
            watch.Watch.tick(stub)
            stub.prompt.assert_not_called()
            user.return_value = True
            watch.Watch.tick(stub)
            watch.Watch.tick(stub)
            self.assertEqual(stub.prompt.call_count, 1)
            self.choose("later")
            self.t += 901
            watch.Watch.tick(stub)
            self.assertEqual(stub.prompt.call_count, 2)
            self.choose("skipped")
            watch.Watch.tick(stub)
            self.assertEqual(stub.prompt.call_count, 2)
            self.t += 86400
            user.return_value = False
            watch.Watch.tick(stub)
            self.assertEqual(stub.prompt.call_count, 2)
            user.return_value = True
            watch.Watch.tick(stub)
            watch.Watch.tick(stub)
            self.assertEqual(stub.prompt.call_count, 3)
            stub.run.assert_not_called()

    def test_db_transaction_rollback(self):
        self.choose("approved")
        self.assertTrue(self.e.poll())
        self.e.db.execute(
            "CREATE TRIGGER fail BEFORE INSERT ON gold BEGIN SELECT RAISE(ABORT,'simulated failure'); END"
        )
        self.t += 60
        self.payload = self.fixture(self.event("replacement", 6.3))
        self.assertFalse(self.e.poll())
        rows, stats, meta = self.e.snapshot()
        self.assertEqual(rows[0]["id"], "us-demo")
        self.assertEqual(stats[0]["peak"], 4.2)
        self.assertIn("simulated failure", meta["error"])
        self.e.db.execute("DROP TRIGGER fail")
        self.t += 60
        self.assertTrue(self.e.poll())
        self.assertEqual(self.e.snapshot()[0][0]["id"], "replacement")

    def test_elapsed_boundaries(self):
        from watch import elapsed

        t = dt.datetime(2026, 12, 31, 23, 59, 45, tzinfo=dt.timezone.utc).timestamp()
        self.assertEqual(elapsed(t, t + 30), "30s ago")
        self.assertEqual(elapsed(t, t + 60), "1m 00s ago")
        self.assertEqual(elapsed(t, t + 3660), "1h 01m ago")
        self.assertEqual(elapsed(t, t + 90001), "1d 1h ago")
        self.assertEqual(elapsed(t + 5, t), "Just now")
        self.assertEqual(elapsed(t + 120, t), "Future time")
        first = dt.datetime.fromisoformat("2026-11-01T01:30:00-04:00")
        second = dt.datetime.fromisoformat("2026-11-01T01:30:00-05:00")
        self.assertEqual(elapsed(first.timestamp(), second.timestamp()), "1h 00m ago")

    def test_live_age_without_fetch(self):
        import watch

        self.choose("approved")
        self.e.poll()
        root = watch.tk.Tk()
        root.withdraw()
        with (
            patch.object(watch.Watch, "tick", lambda *a: None),
            patch.object(watch.time, "time", lambda: self.t),
        ):
            app = watch.Watch(root, self.e, None)
            app.table.selection_set("0")
            app.select()
            self.assertEqual(app.table.set("0", "Elapsed"), "10m 00s ago")
            self.t += 7
            app.refresh_ages(self.t)
            self.assertEqual(app.table.set("0", "Elapsed"), "10m 07s ago")
            self.assertIn("10m 07s ago", app.detail["text"])
            self.assertEqual(self.calls, 1)
            app.reload()
            self.assertEqual(app.chosen, "us-demo")
        root.destroy()

    def test_ui_fixture(self):
        import watch

        self.choose("approved")
        self.payload = self.fixture(self.event(), self.event("second", 5.7))
        self.assertTrue(self.e.poll())
        root = watch.tk.Tk()
        root.withdraw()
        with (
            patch.object(watch.Watch, "tick", lambda *a: None),
            patch.object(watch.time, "time", lambda: self.t),
        ):
            app = watch.Watch(root, self.e, None)
            root.update_idletasks()
            self.assertEqual(app.values[0]["text"], "2")
            app.minmag.set("M 5+")
            self.assertEqual(len(app.view), 1)
            app.query.set("missing")
            self.assertEqual(len(app.view), 0)
            app.reset()
            self.assertEqual(len(app.view), 2)
            self.t += 60
            self.payload = self.fixture(self.event("third", 6.2))
            self.e.poll()
            app.reload()
            self.assertEqual(app.values[1]["text"], "6.2")
            app.map.configure(width=600, height=300)
            app.draw()
        root.destroy()


if __name__ == "__main__":
    unittest.main(verbosity=2)
