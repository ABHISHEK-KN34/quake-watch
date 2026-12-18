# Quake Watch

[![Windows tests](https://github.com/ABHISHEK-KN34/quake-watch/actions/workflows/tests.yml/badge.svg)](https://github.com/ABHISHEK-KN34/quake-watch/actions/workflows/tests.yml)
**Python 3.12 · SQLite · Tkinter · Windows**

Explore earthquakes reported by the USGS over the past 24 hours. Select an epicentre to see its magnitude, depth and local time, or filter by region to see how activity changed hour by hour.

![Quake Watch displaying a world map, hourly histogram and searchable table of 222 earthquakes](docs/dashboard.png)

*Saved USGS snapshot from 18 December 2026. The feed contained 222 earthquakes, including four of magnitude 5 or higher. The largest measured 5.2.*

## My contribution

**[Abhishek Kumar Naik](https://github.com/ABHISHEK-KN34) · Project owner**  
I built Quake Watch with AI-assisted development. My focus was keeping the map, event list and summary statistics consistent as the USGS revises its data.

- **Data engineering.** The pipeline keeps the newest revision of each event, removes events that leave the rolling window and rebuilds the hourly summaries in the same SQLite transaction.
- **Desktop visualization.** The map, histogram and table share the same filters. Event ages update every second without requesting the feed again.
- **Privacy and reliability.** Collection requires daily permission. Offline tests simulate midnight, network failures and permission changes during a request.

## Run on Windows

Use Python 3.12 with Tcl/Tk and Git. The app uses only the Python standard library.

```powershell
git clone https://github.com/ABHISHEK-KN34/quake-watch.git
cd quake-watch
python watch.py
```

Choose **Approve today** to fetch the [USGS past-day GeoJSON feed](https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/all_day.geojson) and refresh about once per minute until local midnight. **Skip today** keeps the app offline. A fresh clone has no data until the first successful refresh.

Try **M 5+**, select a point on the map, then switch from **24 hours** to **6 hours**. The counts and chart follow the selection window. Filters use the feed timestamp, while elapsed times use the PC clock.

**Stop today** revokes permission. Closing the window hides it, and running `python watch.py` again brings it back. Use **Quit** to exit. The standalone version does not install a startup shortcut.

## How a snapshot becomes a chart

| Layer | Stored data | Why it matters |
| --- | --- | --- |
| Bronze | Gzip-compressed responses keyed by SHA-256 | Identical payloads share one record. Successful refreshes prune records older than 48 hours. |
| Silver | Validated events keyed by USGS event ID | A revised magnitude replaces the older reading without double counting. |
| Gold | Counts, peak magnitude and mean depth by UTC hour and magnitude band | Summaries update alongside the event table. The interactive chart uses rolling hours for the filtered events. |

[The pipeline](pipeline.py) keeps the last valid snapshot if a refresh fails. [The dashboard](watch.py) displays the last successful refresh and feed generation time so readers can judge freshness. The database, including daily permission decisions, stays in `earthquakes.sqlite3` beside the code and is excluded from Git.

## Verify locally

```powershell
python -B -m unittest -v test_offline
```

The [12 tests](test_offline.py) use temporary databases and synthetic events. They cover duplicate and revised reports, failed transactions, consent expiry, elapsed times and dashboard interactions. No live USGS request is needed.

## Data and limitations

Data comes from the [USGS Earthquake Hazards Program](https://earthquake.usgs.gov/earthquakes/feed/v1.0/geojson.php). Reports can change after publication. Coastlines are approximate and drawn locally. Quake Watch is an exploratory tool and provides no earthquake warnings.
