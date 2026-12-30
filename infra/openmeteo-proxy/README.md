# Proxy de Open-Meteo

## Por qué existe

Open-Meteo limita su API gratuita por IP. La IP de salida de Render es compartida con otros servicios, así que la
cuota se agota sin que SkyPulse la use (el 30/12/2026 el backend hizo 70 llamadas en 21 horas y recibía 429).
Los [términos de Open-Meteo](https://open-meteo.com/en/terms) recomiendan Cloudflare Workers, donde aplican el
límite por usuario de Cloudflare. El plan gratis de Workers permite 100.000 pedidos por día.

El Worker solo reenvía `GET /v1/forecast` y exige la cabecera `X-Proxy-Secret`.

## Publicarlo

Desde el panel de Cloudflare: **Workers & Pages → Create → Start with Hello World**, nombre
`skypulse-openmeteo`, pegar `src/worker.js`, **Deploy**, y en **Settings → Variables and Secrets** agregar el
secreto `PROXY_SECRET` (un valor largo al azar).

O desde una terminal, en esta carpeta:

```sh
npx wrangler deploy
npx wrangler secret put PROXY_SECRET
```

## Conectarlo (Render, servicio del backend)

| Variable | Valor |
|---|---|
| `OPENMETEO_PROXY_SECRET` | el mismo valor que `PROXY_SECRET` |
| `OPENMETEO_BASE_URL` | `https://skypulse-openmeteo.<subdominio>.workers.dev/v1/forecast` |

Para volver atrás, borrar las dos variables.

## Límite de uso

La API gratuita de Open-Meteo es solo para uso no comercial (sin suscripciones ni publicidad). Si eso cambia,
corresponde un plan pago (`customer-api.open-meteo.com`), no este proxy.

## Tests

```sh
npm test
```
