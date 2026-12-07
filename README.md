# Rochester's Planes, Trains & Automobiles

A home dashboard for the Rochester metro, centered on Perinton, NY, in a 1970s/80s travel style with three tabs. **Planes:** live aircraft near ROC and the small fields, the plane closest to home with its usual route on a map, plus the ROC airfield and U of R sky cameras. **Trains:** Amtrak through Fairport village with the next train on a map, CSX freight behind the house (once the home receiver is set up), Erie Canal notices, and four Fairport cameras. **Automobiles:** crashes, closures, roadwork and road cameras from 511NY, plus the NYSDOT bridge camera. On a TV the tabs rotate every 5 minutes and jump to whichever has something happening near home. Weather now and a 10-day forecast sit on every tab.

- `index.html` is the board. Add `?demo` to the address to see sample data, `?view=tv` or `?view=phone` to force a layout, `?tab=planes|trains|autos` to start on a tab, `?fullscreen=off` to skip full screen. On computers the first click or key press goes full screen.
- `preview.html` is where changes are tried before they replace `index.html`.
- `scripts/collect.py` runs every 15 minutes on GitHub Actions and saves `data/amtrak.json`, `data/weather.json`, `data/canal.json`, `data/boats.json` and `data/traffic.json`.
- Live planes come through a small relay, `relay/plane-relay.js`, run as a free Cloudflare Worker, because the plane feeds don't let other websites read them directly. Its address goes in `PLANE_RELAY` in `index.html`.
- Boats need a free key from aisstream.io, saved as the repository secret `AISSTREAM_API_KEY`.
- Roads (crashes, closures, roadwork and road cameras) need a free 511NY developer key, saved as the repository secret `NY511_API_KEY`.
- Canal season dates are set in `index.html` (`SEASON`). Update them each year from the Canal Corporation's notice.

Data: Amtraker (amtraker.com), NYS Canal Corporation Notices to Mariners, aisstream.io, 511NY, airplanes.live and adsb.lol (aircraft), adsbdb (flight routes), Open-Meteo (10-day forecast), National Weather Service, OpenFreeMap and OpenStreetMap (maps), NYSDOT (bridge camera). Fairport train times are estimates from Rochester station times.
