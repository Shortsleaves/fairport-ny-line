// Relay for Rochester's Planes, Trains & Automobiles (a Cloudflare Worker, free plan)
// Fetches data the board can't read directly and passes it to the board only:
//   /?lat=..&lon=..&dist=..            live aircraft near Rochester (airplanes.live, adsb.lol backup)
//   /tomtom/flow/{z}/{x}/{y}.png       TomTom traffic-speed map tiles (needs the TOMTOM_KEY secret)
//   /tomtom/incidents                  TomTom crashes, jams and closures around Rochester (needs TOMTOM_KEY)
//   /callsign?cs=RPA3470,UAL3470       find a flight by call sign anywhere it's flying
//
// Setup: Cloudflare dashboard > Workers & Pages > plane-relay > Edit code > replace everything with this
// file > Deploy. For TomTom: Settings > Variables and Secrets > Add > type Secret, name TOMTOM_KEY,
// paste the key from developer.tomtom.com > Deploy. The key stays in Cloudflare, never in the board's code.

const ALLOWED_ORIGIN = 'https://shortsleaves.github.io';   // only the board may use this relay
const FEEDS = [
  (lat, lon, dist) => `https://api.airplanes.live/v2/point/${lat}/${lon}/${dist}`,
  (lat, lon, dist) => `https://api.adsb.lol/v2/lat/${lat}/lon/${lon}/dist/${dist}`,
];
// Rochester metro box for TomTom incidents: west, south, east, north
const ROCHESTER_BOX = '-77.95,42.85,-77.10,43.35';   // covers 15 miles around Perinton
const INCIDENT_FIELDS = '{incidents{type,geometry{type,coordinates},properties{iconCategory,magnitudeOfDelay,events{description},startTime,from,to,roadNumbers,delay}}}';

const cors = {
  'Access-Control-Allow-Origin': ALLOWED_ORIGIN,
  'Access-Control-Allow-Methods': 'GET',
  'Vary': 'Origin',
};
const json = (body, status = 200, extra = {}) =>
  new Response(body, { status, headers: { ...cors, 'Content-Type': 'application/json', ...extra } });

export default {
  async fetch(request, env) {
    if (request.method === 'OPTIONS') return new Response(null, { headers: cors });
    const url = new URL(request.url);

    // ---- TomTom traffic-speed tiles ----
    const tile = url.pathname.match(/^\/tomtom\/flow\/(\d{1,2})\/(\d+)\/(\d+)\.png$/);
    if (tile) {
      if (!env.TOMTOM_KEY) return new Response('no TomTom key', { status: 503, headers: cors });
      const [, z, x, y] = tile;
      if (Number(z) < 6 || Number(z) > 16) return new Response('zoom out of range', { status: 400, headers: cors });
      const r = await fetch(`https://api.tomtom.com/traffic/map/4/tile/flow/relative0/${z}/${x}/${y}.png?tileSize=256&key=${env.TOMTOM_KEY}`,
        { cf: { cacheTtl: 120, cacheEverything: true } });
      return new Response(r.body, { status: r.status, headers: { ...cors, 'Content-Type': 'image/png', 'Cache-Control': 'max-age=120' } });
    }

    // ---- TomTom incidents around Rochester ----
    if (url.pathname === '/tomtom/incidents') {
      if (!env.TOMTOM_KEY) return json('{"error":"no TomTom key"}', 503);
      const r = await fetch(`https://api.tomtom.com/traffic/services/5/incidentDetails?bbox=${ROCHESTER_BOX}&fields=${encodeURIComponent(INCIDENT_FIELDS)}&language=en-US&timeValidityFilter=present&key=${env.TOMTOM_KEY}`,
        { cf: { cacheTtl: 120, cacheEverything: true } });
      return json(await r.text(), r.status, { 'Cache-Control': 'max-age=120' });
    }

    // ---- Find flights by call sign anywhere they're flying (for ROC flights still far away) ----
    // /callsign?cs=RPA3470,UAL3470  -> the first one found in the air, or {"ac":[]}
    if (url.pathname === '/callsign') {
      const list = (url.searchParams.get('cs') || '').toUpperCase().split(',').filter(c => /^[A-Z]{3}\d{1,4}[A-Z]?$/.test(c)).slice(0, 6);
      for (const cs of list) {
        for (const base of ['https://api.adsb.lol/v2/callsign/', 'https://api.airplanes.live/v2/callsign/']) {
          try {
            const r = await fetch(base + cs, {
              headers: { 'User-Agent': 'rochester-planes-trains-automobiles (personal home board)' },
              cf: { cacheTtl: 30, cacheEverything: true },
            });
            if (!r.ok) continue;
            const j = await r.json();
            const ac = (j.ac || j.aircraft || []).filter(a => typeof a.lat === 'number');
            if (ac.length) return json(JSON.stringify({ cs, ac }), 200, { 'Cache-Control': 'max-age=30' });
            break;   // this feed answered and the call sign isn't flying; try the next call sign
          } catch (e) { /* try the other feed */ }
        }
      }
      return json('{"ac":[]}', 200, { 'Cache-Control': 'max-age=30' });
    }

    // ---- Live aircraft (only numbers near Rochester are accepted) ----
    const q = url.searchParams;
    const lat = Number(q.get('lat') ?? 43.12), lon = Number(q.get('lon') ?? -77.55), dist = Number(q.get('dist') ?? 45);
    if (!(lat > 42 && lat < 44.5 && lon > -79 && lon < -76 && dist > 0 && dist <= 60)) {
      return json('{"error":"outside the Rochester area"}', 400);
    }
    for (const make of FEEDS) {
      try {
        const r = await fetch(make(lat.toFixed(2), lon.toFixed(2), Math.round(dist)), {
          headers: { 'User-Agent': 'rochester-planes-trains-automobiles (personal home board)' },
          cf: { cacheTtl: 10, cacheEverything: true },
        });
        if (r.ok) return json(await r.text(), 200, { 'Cache-Control': 'max-age=10' });
      } catch (e) { /* try the next feed */ }
    }
    return json('{"error":"plane feeds not reachable"}', 502);
  },
};
