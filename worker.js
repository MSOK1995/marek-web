// Worker in front of the static site. Only /api/* runs here (assets.run_worker_first); every other
// request is served straight from dist/ without invoking this code.
//
// GET /api/reviews -> rating, review count and up to 5 Google reviews of the practice, fetched live
// from Places API (New) on every request. The visitor's browser never talks to Google, and the key
// stays in the Worker secret GOOGLE_PLACES_KEY (Cloudflare dashboard -> Settings -> Variables and Secrets).
// No caching on purpose: Google's Places terms do not allow storing review content.
// Cost guard: cap "Place Details" requests per day in Google Cloud (Quotas), see README.

const json = (data, status = 200) => new Response(JSON.stringify(data), {
  status,
  headers: { 'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store' },
});

export default {
  async fetch(req, env) {
    const url = new URL(req.url);
    if (url.pathname !== '/api/reviews' || req.method !== 'GET') return env.ASSETS.fetch(req);
    if (!env.GOOGLE_PLACES_KEY) return json({ error: 'not configured' }, 503);
    try {
      // the Place ID comes from content/site.yml (build.py writes it to dist/google-place.json)
      const cfg = await env.ASSETS.fetch(new URL('/google-place.json', url));
      const { place } = cfg.ok ? await cfg.json() : {};
      if (!place) return json({ error: 'not configured' }, 503);
      const r = await fetch(`https://places.googleapis.com/v1/places/${encodeURIComponent(place)}?languageCode=de`, {
        headers: { 'X-Goog-Api-Key': env.GOOGLE_PLACES_KEY, 'X-Goog-FieldMask': 'rating,userRatingCount,reviews' },
        signal: AbortSignal.timeout(5000),
      });
      if (!r.ok) {
        console.log('places error', r.status, (await r.text()).slice(0, 300));
        return json({ error: 'upstream' }, 502);
      }
      const p = await r.json();
      return json({
        rating: p.rating ?? null,
        count: p.userRatingCount ?? 0,
        reviews: (p.reviews || []).map(v => ({
          rating: v.rating ?? 0,
          text: v.text?.text || v.originalText?.text || '',
          when: v.relativePublishTimeDescription || '',
          author: v.authorAttribution?.displayName || '',
          authorUri: v.authorAttribution?.uri || '',
        })).filter(v => v.text),
      });
    } catch (e) {
      console.log('reviews failed', String(e));
      return json({ error: 'upstream' }, 502);
    }
  },
};
