"""Collect data for the Fairport NY Line board.

Runs on GitHub Actions every 15 minutes and writes these files into site/data/:
  amtrak.json  - Amtrak trains that pass Fairport (copy of the Amtraker feed, filtered)
  canal.json   - Erie Canal notices for Pittsford to Macedon (from canals.ny.gov)
  weather.json - current conditions at KROC and active alerts for Perinton (api.weather.gov)
  boats.json   - boats broadcasting AIS between Pittsford and Macedon (from aisstream.io)

Each part fails on its own: if one source is down, the others still update and
the file keeps its previous contents with an "error" note.
"""
import asyncio
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from html import unescape
from pathlib import Path

import requests

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "site/data")
OUT.mkdir(parents=True, exist_ok=True)
NOW = datetime.now(timezone.utc)
UA = {"User-Agent": "fairport-ny-line (personal train board; github.com/Shortsleaves/fairport-ny-line)"}

# Pittsford to Macedon along the canal, as [south-west corner, north-east corner] in [lat, lon]
BOX = [[43.04, -77.56], [43.13, -77.24]]
# Words that mark a canal notice as being in our stretch
PLACES = re.compile(r"Pittsford|Fairport|Perinton|Bushnell|Macedon|E-?3[0-3]\b|E-?128\b", re.I)
SEASON = re.compile(r"Navigation Season|Last Day of Navigation|Canal System (Closing|Opening)", re.I)


def load(name):
    try:
        return json.loads((OUT / name).read_text())
    except Exception:
        return {}


def save(name, data):
    (OUT / name).write_text(json.dumps(data, indent=1))


# ---------- Amtrak ----------
def amtrak():
    try:
        r = requests.get("https://api-v3.amtraker.com/v3/trains", headers=UA, timeout=30)
        r.raise_for_status()
        keep = {}
        for num, runs in r.json().items():
            for tr in runs or []:
                codes = [s.get("code") for s in tr.get("stations", [])]
                if "ROC" in codes and "SYR" in codes:
                    keep.setdefault(num, []).append(tr)
        save("amtrak.json", {"updated": NOW.isoformat(), "trains": keep})
        print(f"amtrak: {sum(len(v) for v in keep.values())} trains")
    except Exception as e:
        old = load("amtrak.json")
        old["error"] = f"{NOW.isoformat()}: {e}"
        save("amtrak.json", old)
        print("amtrak failed:", e)


# ---------- Weather (National Weather Service) ----------
POINT = (43.09, -77.47)   # Perinton, near the canal
STATION = "KROC"          # Rochester airport, nearest NWS observation station
COMPASS = ["N","NE","E","SE","S","SW","W","NW"]


def weather():
    try:
        r = requests.get(f"https://api.weather.gov/stations/{STATION}/observations/latest", headers=UA, timeout=30)
        r.raise_for_status()
        p = r.json()["properties"]
        c = lambda v: None if v is None else v * 9 / 5 + 32
        temp = c((p.get("temperature") or {}).get("value"))
        feels = c((p.get("windChill") or {}).get("value")) or c((p.get("heatIndex") or {}).get("value")) or temp
        kmh = (p.get("windSpeed") or {}).get("value")
        deg = (p.get("windDirection") or {}).get("value")
        a = requests.get(f"https://api.weather.gov/alerts/active?point={POINT[0]},{POINT[1]}", headers=UA, timeout=30)
        a.raise_for_status()
        alerts = [{"event": f["properties"].get("event"), "ends": f["properties"].get("ends") or f["properties"].get("expires"),
                   "headline": f["properties"].get("headline")} for f in a.json().get("features", [])]
        save("weather.json", {"updated": NOW.isoformat(), "observed": p.get("timestamp"), "tempF": temp, "feelsF": feels,
                              "cond": p.get("textDescription"), "windMph": None if kmh is None else kmh * 0.621371,
                              "windDir": None if deg is None else COMPASS[int((deg + 22.5) // 45) % 8], "alerts": alerts})
        print(f"weather: {temp} F, {p.get('textDescription')}, {len(alerts)} alerts")
    except Exception as e:
        old = load("weather.json")
        old["error"] = f"{NOW.isoformat()}: {e}"
        save("weather.json", old)
        print("weather failed:", e)


# ---------- Canal notices ----------
def parse_alerts(html):
    """Pull (date, title, url) from the Canal Alerts page."""
    out = []
    pat = re.compile(r"(\d{2}/\d{2}/\d{4}\s+\d{1,2}:\d{2}\s*[AP]M)(.*?)<a[^>]+href=\"([^\"]*Canal-Alerts/Message\?id=\d+)\"[^>]*>(.*?)</a>", re.S | re.I)
    for m in pat.finditer(html):
        if len(re.sub(r"<[^>]+>", "", m.group(2)).strip()) > 40:
            continue  # the date belongs to something else
        title = unescape(re.sub(r"<[^>]+>", "", m.group(4))).strip()
        url = m.group(3)
        if url.startswith("/"):
            url = "https://www.canals.ny.gov" + url
        try:
            when = datetime.strptime(re.sub(r"\s+", " ", m.group(1)), "%m/%d/%Y %I:%M %p").strftime("%Y-%m-%dT%H:%M")
        except ValueError:
            continue
        out.append({"date": when, "title": title, "url": url})
    return out


MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
DATE_RE = re.compile(r"(" + MONTHS + r")\.?\s+(\d{1,2}),?\s+(\d{4})")
FIXED = re.compile(r"repaired|reopened|restored|resum", re.I)


def notice_dates(text):
    """Dates written in a notice, as date objects, in the order they appear."""
    out = []
    for m in DATE_RE.finditer(text):
        try:
            out.append(datetime.strptime(f"{m.group(1)} {m.group(2)} {m.group(3)}", "%B %d %Y").date())
        except ValueError:
            pass
    return out


def add_status(alert, all_ours):
    """Set alert['status'] to active / upcoming / past when the notice text gives dates.
    Leaves it unset (the board then shows 'posted N days ago') when it can't tell."""
    today = datetime.now(timezone(timedelta(hours=-5))).date()
    try:
        r = requests.get(alert["url"], headers=UA, timeout=30)
        r.raise_for_status()
        text = unescape(re.sub(r"<[^>]+>", " ", r.text))
        text = re.sub(r"\s+", " ", text)
    except Exception as e:
        print("notice page failed:", alert["url"], e)
        return
    posted = datetime.fromisoformat(alert["date"]).date()
    if re.search(r"until further notice", text, re.I):
        # Open-ended: active unless a newer notice for the same stretch says it was fixed
        newer_fix = any(FIXED.search(o["title"]) and o["date"] > alert["date"] for o in all_ours)
        alert["status"] = "past" if newer_fix else "active"
        return
    dates = notice_dates(text)
    if len(dates) > 1 and dates[0] == posted:
        dates = dates[1:]  # first date is the notice's own heading
    dates = [d for d in dates if abs((d - posted).days) < 200]
    if not dates:
        return
    start, end = min(dates), max(dates)
    alert["start"], alert["end"] = start.isoformat(), end.isoformat()
    alert["status"] = "upcoming" if today < start else "past" if today > end else "active"


def canal():
    try:
        r = requests.get("https://www.canals.ny.gov/Boating-Information/Canal-Alerts", headers=UA, timeout=30)
        r.raise_for_status()
        alerts = parse_alerts(r.text)
        if not alerts:
            raise ValueError("no notices found on the page (layout may have changed)")
        ours = [a for a in alerts if PLACES.search(a["title"])][:6]
        for a in ours:
            add_status(a, ours)
        season = [a for a in alerts if SEASON.search(a["title"])][:2]
        save("canal.json", {"updated": NOW.isoformat(), "alerts": ours, "season": season})
        print(f"canal: {len(alerts)} notices, {len(ours)} in Pittsford-Macedon")
    except Exception as e:
        old = load("canal.json")
        old["error"] = f"{NOW.isoformat()}: {e}"
        save("canal.json", old)
        print("canal failed:", e)


# ---------- Boats (AIS) ----------
async def listen(key, seconds):
    import websockets
    seen = {}
    sub = {"APIKey": key, "BoundingBoxes": [BOX]}
    async with websockets.connect(os.environ.get("AIS_URL", "wss://stream.aisstream.io/v0/stream"), open_timeout=20) as ws:
        await ws.send(json.dumps(sub))
        end = asyncio.get_event_loop().time() + seconds
        while True:
            left = end - asyncio.get_event_loop().time()
            if left <= 0:
                break
            try:
                raw = await asyncio.wait_for(ws.recv(), timeout=left)
            except asyncio.TimeoutError:
                break
            msg = json.loads(raw)
            if "error" in msg:
                raise RuntimeError(msg["error"])
            meta = msg.get("MetaData", {})
            mmsi = meta.get("MMSI")
            if not mmsi:
                continue
            b = seen.setdefault(str(mmsi), {"mmsi": mmsi})
            name = (meta.get("ShipName") or "").strip()
            if name:
                b["name"] = name
            if meta.get("latitude") is not None:
                b["lat"], b["lon"] = meta["latitude"], meta["longitude"]
            body = next(iter(msg.get("Message", {}).values()), {}) or {}
            if "Sog" in body:
                b["knots"] = body["Sog"]
            if "Cog" in body:
                b["course"] = body["Cog"]
            b["seen"] = NOW.isoformat()
    return seen


def boats():
    key = os.environ.get("AISSTREAM_API_KEY", "").strip()
    old = load("boats.json")
    if not key:
        old.update({"updated": NOW.isoformat(), "note": "No AIS key set yet", "boats": old.get("boats", [])})
        save("boats.json", old)
        print("boats: skipped (no key)")
        return
    try:
        fresh = asyncio.run(listen(key, int(os.environ.get("AIS_SECONDS", "90"))))
        # Keep boats heard in the last 2 hours; boats only report every few minutes
        merged = {str(b["mmsi"]): b for b in old.get("boats", [])}
        for k, b in fresh.items():
            merged[k] = {**merged.get(k, {}), **b}
        cutoff = NOW - timedelta(hours=2)
        keep = [b for b in merged.values() if "lat" in b and datetime.fromisoformat(b["seen"]) > cutoff]
        save("boats.json", {"updated": NOW.isoformat(), "boats": keep})
        print(f"boats: heard {len(fresh)}, showing {len(keep)}")
    except Exception as e:
        old["error"] = f"{NOW.isoformat()}: {e}"
        save("boats.json", old)
        print("boats failed:", e)


if __name__ == "__main__":
    amtrak()
    weather()
    canal()
    boats()
