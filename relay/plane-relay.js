// Plane relay for Rochester's Planes, Trains & Automobiles
// A Cloudflare Worker (free plan) that fetches live aircraft near Rochester and passes them to the board.
// The plane feeds don't let other websites read them directly; this adds that permission for the board only.
//
// Setup: Cloudflare dashboard > Workers & Pages > Create > Worker > name it "plane-relay" > Deploy >
// Edit code > replace everything with this file > Deploy. Then send the worker's address
// (like https://plane-relay.<your-name>.workers.dev) so it can be added to the board.

const ALLOWED_ORIGIN = 'https://shortsleaves.github.io';   // only the board may use this relay
const FEEDS = [
  (lat, lon, dist) => `https://api.airplanes.live/v2/point/${lat}/${lon}/${dist}`,
  (lat, lon, dist) => `https://api.adsb.lol/v2/lat/${lat}/lon/${lon}/dist/${dist}`,
];

export default {
  async fetch(request) {
    const cors = {
      'Access-Control-Allow-Origin': ALLOWED_ORIGIN,
      'Access-Control-Allow-Methods': 'GET',
      'Vary': 'Origin',
    };
    if (request.method === 'OPTIONS') return new Response(null, { headers: cors });

    // Only numbers near Rochester are accepted, so the relay can't be used for anything else
    const q = new URL(request.url).searchParams;
    const lat = Number(q.get('lat') ?? 43.12), lon = Number(q.get('lon') ?? -77.55), dist = Number(q.get('dist') ?? 45);
    if (!(lat > 42 && lat < 44.5 && lon > -79 && lon < -76 && dist > 0 && dist <= 60)) {
      return new Response('{"error":"outside the Rochester area"}', { status: 400, headers: { ...cors, 'Content-Type': 'application/json' } });
    }

    // Try each feed in turn; Cloudflare keeps an answer for 10 seconds so several screens share one request
    for (const make of FEEDS) {
      try {
        const r = await fetch(make(lat.toFixed(2), lon.toFixed(2), Math.round(dist)), {
          headers: { 'User-Agent': 'rochester-planes-trains-automobiles (personal home board)' },
          cf: { cacheTtl: 10, cacheEverything: true },
        });
        if (r.ok) {
          return new Response(await r.text(), {
            headers: { ...cors, 'Content-Type': 'application/json', 'Cache-Control': 'max-age=10' },
          });
        }
      } catch (e) { /* try the next feed */ }
    }
    return new Response('{"error":"plane feeds not reachable"}', { status: 502, headers: { ...cors, 'Content-Type': 'application/json' } });
  },
};
