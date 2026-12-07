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


# ---------- Roads (511NY) ----------
# Home point: center of the Town of Perinton (Wikipedia: 43.083 N, 77.433 W), same as the board, not the house.
HOME = (43.083, -77.433)
EVENT_MILES = 10      # crashes, closures and roadwork kept within this distance of home
CAMERA_MILES = 15     # cameras kept within this distance
# Cameras Andrew picked; matched by name so they come first in the camera tabs
WANTED_CAMS = [("Ayrault at Turk Hill", re.compile(r"Ayrault.*Turk Hill|Turk Hill.*Ayrault", re.I)),
               ("I-390 Airport Tunnel", re.compile(r"(I-?390|390).*(Airport|Tunnel)|(Airport|Tunnel).*(I-?390|390)", re.I))]


def miles(lat1, lon1, lat2, lon2):
    from math import radians, sin, cos, asin, sqrt
    dl, dn = radians(lat2 - lat1), radians(lon2 - lon1)
    h = sin(dl / 2) ** 2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(dn / 2) ** 2
    return 2 * 3958.8 * asin(sqrt(h))


def when(v):
    """511NY dates come as epoch seconds or as text; return ISO text or None."""
    if v in (None, ""):
        return None
    try:
        return datetime.fromtimestamp(int(v), timezone.utc).isoformat()
    except (TypeError, ValueError):
        return str(v)


def traffic():
    key = os.environ.get("NY511_API_KEY", "").strip()
    old = load("traffic.json")
    if not key:
        save("traffic.json", {"updated": NOW.isoformat(), "note": "No 511NY key set yet", "events": [], "cameras": []})
        print("traffic: skipped (no key)")
        return
    out = {"updated": NOW.isoformat(), "events": old.get("events", []), "cameras": old.get("cameras", [])}
    try:
        r = requests.get("https://511ny.org/api/getevents", params={"key": key, "format": "json"}, headers=UA, timeout=45)
        r.raise_for_status()
        ev = []
        for e in r.json():
            lat, lon = e.get("Latitude"), e.get("Longitude")
            if lat is None or lon is None:
                continue
            d = miles(HOME[0], HOME[1], float(lat), float(lon))
            if d > EVENT_MILES:
                continue
            ev.append({"id": e.get("ID"), "type": e.get("EventType"), "subtype": e.get("EventSubType"),
                       "road": e.get("RoadwayName"), "dir": e.get("DirectionOfTravel"),
                       "desc": e.get("Description"), "lanes": e.get("LanesAffected"),
                       "reported": when(e.get("Reported") or e.get("StartDate")), "updatedAt": when(e.get("LastUpdated")),
                       "lat": float(lat), "lon": float(lon), "miles": round(d, 1)})
        out["events"] = sorted(ev, key=lambda x: x["miles"])
        print(f"traffic: {len(ev)} events within {EVENT_MILES} mi")
    except Exception as e:
        out["error"] = f"{NOW.isoformat()} events: {e}"
        print("traffic events failed:", e)
    try:
        r = requests.get("https://511ny.org/api/getcameras", params={"key": key, "format": "json"}, headers=UA, timeout=45)
        r.raise_for_status()
        cams = []
        for c in r.json():
            lat, lon = c.get("Latitude"), c.get("Longitude")
            if lat is None or lon is None or c.get("Disabled") or c.get("Blocked"):
                continue
            d = miles(HOME[0], HOME[1], float(lat), float(lon))
            name = c.get("Name") or c.get("RoadwayName") or "Camera"
            pick = next((label for label, rx in WANTED_CAMS if rx.search(name)), None)
            if d > CAMERA_MILES and not pick:
                continue
            cams.append({"id": c.get("ID"), "name": name, "pick": pick, "url": c.get("Url"), "video": c.get("VideoUrl"),
                         "lat": float(lat), "lon": float(lon), "miles": round(d, 1)})
        cams.sort(key=lambda x: (x["pick"] is None, x["miles"]))
        out["cameras"] = cams[:12]
        found = [c["pick"] for c in cams if c["pick"]]
        print(f"traffic: {len(cams)} cameras nearby; picked found: {found or 'none'}")
    except Exception as e:
        out["error"] = f"{NOW.isoformat()} cameras: {e}"
        print("traffic cameras failed:", e)
    save("traffic.json", out)


# ---------- ROC arrivals and departures (from rocairport.com's own flight boards) ----------
def roc_board(kind):
    """Read rocairport.com/arrivals or /departures. Each row: airline, city, flight number, gate, status, times."""
    from zoneinfo import ZoneInfo
    et = ZoneInfo("America/New_York")
    now_et = NOW.astimezone(et)
    r = requests.get(f"https://www.rocairport.com/{kind}", headers=UA, timeout=45)
    r.raise_for_status()
    html = r.text
    tag = lambda s: re.sub(r"<[^>]+>", " ", s)
    clean = lambda s: re.sub(r"\s+", " ", unescape(tag(s))).strip()

    def when(block):
        # "12/7 6:20pm" (the date sits in its own span); returns ISO time in Eastern
        m = re.search(r"(\d{1,2})/(\d{1,2})\s+(\d{1,2}):(\d{2})\s*([ap]m)", clean(block), re.I)
        if not m:
            return None
        mo, d, h, mi, ap = int(m[1]), int(m[2]), int(m[3]) % 12, int(m[4]), m[5].lower()
        h += 12 if ap == "pm" else 0
        year = now_et.year + (1 if mo < now_et.month - 6 else 0) - (1 if mo > now_et.month + 6 else 0)
        return datetime(year, mo, d, h, mi, tzinfo=et).isoformat()

    out = []
    for row in re.split(r'<div class="fl-row"', html)[1:]:
        row = row.split('<div class="fl-row"')[0]
        code = re.search(r"airline-logos/([A-Z0-9]{2})\.", row)
        airline = re.search(r'class="fl-airline">(.*?)</div>', row, re.S)
        city = re.search(r'class="fl-city">(.*?)</div>', row, re.S)
        no = re.search(r'class="fl-no">(.*?)</div>', row, re.S)
        status = re.search(r'class="fl-status">(.*?)</div>', row, re.S)
        sched = re.search(r'class="fl-scheduled">(.*?)</div>', row, re.S)
        actual = re.search(r'class="fl-actual">(.*?)</div>', row, re.S)
        if not (no and city):
            continue
        parts = [p.strip() for p in clean(no[1]).split("/")]
        out.append({
            "kind": "arrival" if kind == "arrivals" else "departure",
            "airline": clean(airline[1]) if airline else "",
            "code": code[1] if code else "",
            "number": parts[0],
            "gate": parts[1] if len(parts) > 1 else "",
            "city": clean(city[1]),
            "status": clean(status[1]) if status else "",
            "scheduled": when(sched[1]) if sched else None,
            "expected": when(actual[1]) if actual else None,
        })
    return out


def roc():
    old = load("roc_flights.json")
    try:
        flights = roc_board("arrivals") + roc_board("departures")
        # Keep from an hour ago to six hours ahead; the board shows the next three hours
        lo, hi = NOW - timedelta(hours=1), NOW + timedelta(hours=6)
        keep = []
        for f in flights:
            t = f["expected"] or f["scheduled"]
            if t and lo <= datetime.fromisoformat(t) <= hi:
                keep.append(f)
        save("roc_flights.json", {"updated": NOW.isoformat(), "flights": keep})
        print(f"roc: {len(flights)} on the boards, {len(keep)} within the window")
    except Exception as e:
        old["error"] = f"{NOW.isoformat()}: {e}"
        save("roc_flights.json", old)
        print("roc failed:", e)


if __name__ == "__main__":
    amtrak()
    weather()
    canal()
    boats()
    traffic()
    roc()
