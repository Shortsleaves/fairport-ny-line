# Perinton NY train board

A home board for Perinton, NY: four live cameras (Virtual Railfan Fairport West, plus Canal East of Main St., Fairport Wetlands East and Liftbridge Lane West / Festival Site), switched with tabs under the video, CSX freight behind the house (once the home receiver is set up), Amtrak trains through Fairport village, Erie Canal notices between Pittsford and Macedon, and National Weather Service conditions. December theme.

- `index.html` is the board. Add `?demo` to the address to see sample data, `?view=tv` or `?view=phone` to force a layout.
- `scripts/collect.py` runs every 15 minutes on GitHub Actions and saves `data/amtrak.json`, `data/weather.json`, `data/canal.json` and `data/boats.json`.
- Boats need a free key from aisstream.io, saved as the repository secret `AISSTREAM_API_KEY`.
- Canal season dates are set in `index.html` (`SEASON`). Update them each year from the Canal Corporation's notice.

Data: Amtraker (amtraker.com), NYS Canal Corporation Notices to Mariners, aisstream.io. Fairport train times are estimates from Rochester station times.
