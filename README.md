# Rochester's Planes, Trains & Automobiles

A home board for Perinton, NY: four live cameras (Virtual Railfan Fairport West, plus Canal East of Main St., Fairport Wetlands East and Liftbridge Lane West / Festival Site), switched with tabs under the video, CSX freight behind the house (once the home receiver is set up), Amtrak trains through Fairport village, Erie Canal notices between Pittsford and Macedon, and National Weather Service conditions. December theme.

- `index.html` is the board. Add `?demo` to the address to see sample data, `?view=tv` or `?view=phone` to force a layout.
- `preview.html` is the Rochester's Planes, Trains & Automobiles dashboard in progress (same `?demo`, `?view=` options, plus `?tab=planes|trains|autos` and `?sound=on`, which turns on the plane chime, crossing bell and road beep without a tap). It replaces `index.html` once approved.
- `scripts/collect.py` runs every 15 minutes on GitHub Actions and saves `data/amtrak.json`, `data/weather.json`, `data/canal.json`, `data/boats.json` and `data/traffic.json`.
- Boats need a free key from aisstream.io, saved as the repository secret `AISSTREAM_API_KEY`.
- Roads (crashes, closures, roadwork and road cameras) need a free 511NY developer key, saved as the repository secret `NY511_API_KEY`.
- Canal season dates are set in `index.html` (`SEASON`). Update them each year from the Canal Corporation's notice.

Data: Amtraker (amtraker.com), NYS Canal Corporation Notices to Mariners, aisstream.io, 511NY, airplanes.live and adsb.lol (aircraft), adsbdb (flight routes), Open-Meteo (10-day forecast), National Weather Service, OpenFreeMap and OpenStreetMap (maps), NYSDOT (bridge camera). Fairport train times are estimates from Rochester station times.
