import assert from 'node:assert/strict';
import { afterEach, test } from 'node:test';

import worker from '../src/worker.js';

const realFetch = globalThis.fetch;
afterEach(() => {
  globalThis.fetch = realFetch;
});

function upstream(response) {
  const calls = [];
  globalThis.fetch = async (url, init) => {
    calls.push({ url: String(url), init });
    return response;
  };
  return calls;
}

const env = { PROXY_SECRET: 's3cret' };
const ask = (path, { secret = 's3cret', method = 'GET' } = {}) =>
  new Request(`https://proxy.example.workers.dev${path}`, {
    method,
    headers: secret === null ? {} : { 'X-Proxy-Secret': secret, 'CF-Connecting-IP': '203.0.113.9' },
  });

test('forwards the query to Open-Meteo without any header of the caller', async () => {
  const calls = upstream(new Response('{"ok":1}', { headers: { 'Content-Type': 'application/json' } }));
  const response = await worker.fetch(ask('/v1/forecast?latitude=-31.4&current=temperature_2m'), env);
  assert.equal(response.status, 200);
  assert.equal(await response.text(), '{"ok":1}');
  assert.equal(calls[0].url, 'https://api.open-meteo.com/v1/forecast?latitude=-31.4&current=temperature_2m');
  assert.equal(calls[0].init, undefined);
});

test('passes a 429 through with its body and Retry-After', async () => {
  upstream(new Response('{"reason":"x"}', { status: 429, headers: { 'Retry-After': '30' } }));
  const response = await worker.fetch(ask('/v1/forecast'), env);
  assert.equal(response.status, 429);
  assert.equal(response.headers.get('Retry-After'), '30');
  assert.equal(await response.text(), '{"reason":"x"}');
});

for (const [name, request, environment, status] of [
  ['no secret', ask('/v1/forecast', { secret: null }), env, 401],
  ['wrong secret', ask('/v1/forecast', { secret: 's3creT' }), env, 401],
  ['secret not configured', ask('/v1/forecast', { secret: '' }), {}, 401],
  ['another path', ask('/v1/archive'), env, 404],
  ['another method', ask('/v1/forecast', { method: 'POST' }), env, 405],
]) {
  test(`refuses without calling Open-Meteo: ${name}`, async () => {
    const calls = upstream(new Response('nope'));
    const response = await worker.fetch(request, environment);
    assert.equal(response.status, status);
    assert.equal(calls.length, 0);
  });
}
