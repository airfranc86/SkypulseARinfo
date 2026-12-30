// Forwards GET /v1/forecast to Open-Meteo so SkyPulse's calls do not leave from Render's shared IP.
// Open-Meteo limits Cloudflare Workers per Cloudflare user instead of per IP: https://open-meteo.com/en/terms
const UPSTREAM = 'https://api.open-meteo.com/v1/forecast';

function refuse(status) {
  return new Response(null, { status });
}

export default {
  async fetch(request, env) {
    // Without a configured secret everything is refused: this must never be an open proxy.
    if (!env.PROXY_SECRET || request.headers.get('X-Proxy-Secret') !== env.PROXY_SECRET) return refuse(401);
    const url = new URL(request.url);
    if (url.pathname !== '/v1/forecast') return refuse(404);
    if (request.method !== 'GET') return refuse(405);
    // Only the query string travels: no header of the caller reaches Open-Meteo.
    return fetch(UPSTREAM + url.search);
  },
};
