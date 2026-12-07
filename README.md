# Fairport NY Line

A home board for Amtrak trains passing Fairport, NY, plus Erie Canal notices and boats between Pittsford and Macedon.

- `index.html` is the board. Add `?demo` to the address to see sample data, `?view=tv` or `?view=phone` to force a layout.
- `scripts/collect.py` runs every 15 minutes on GitHub Actions and saves `data/amtrak.json`, `data/canal.json` and `data/boats.json`.
- Boats need a free key from aisstream.io, saved as the repository secret `AISSTREAM_API_KEY`.
- Canal season dates are set in `index.html` (`SEASON`). Update them each year from the Canal Corporation's notice.

Data: Amtraker (amtraker.com), NYS Canal Corporation Notices to Mariners, aisstream.io. Fairport train times are estimates from Rochester station times.
