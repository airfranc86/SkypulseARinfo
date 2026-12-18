# Auditoría E2E de SkypulseAR

- **Fecha:** 2026-12-18 · **Base:** `main` @ `96af421` (incluye #216 y #217) · **Rama:** `airfranc86/auditoria-e2e-012330`
- **Alcance:** `apps/frontend` (producción `https://skypulse-ar.vercel.app`, API `https://skypulse-api-mund.onrender.com`). Auditoría de **solo lectura**: no se tocó código de la app, ni el `src/` legado, ni `odd/`, ni `docs/`. Nada commiteado.
- **Cuota/datos reales:** 0 preguntas a Mora en producción (se verificó: 0 `POST` salieron), 0 suscripciones push, 0 notificaciones. Producción se recorrió solo con `GET` y sin aceptar cookies de analítica.

> **Nota sobre los archivos que cita este informe.** Las capturas y scripts de `auditoria-evidencia/`, las configuraciones `e2e.config.ts` y `e2e.hallazgos.config.ts` y los tests e2e de `tests/` de la raíz (`tests/*.e2e.ts`, `tests/support/`, `tests/fixtures/`, `tests/hallazgos/`) **no se subieron al repositorio**: quedaron solo en el equipo donde se hizo la auditoría. Las rutas se dejan como referencia de cómo se hizo y de cómo reproducirlo; en este repo no existen. Lo que sí está en el repo son las correcciones y sus tests: `apps/frontend/tests/cotaAyudaAccesible.test.ts`, `apps/frontend/tests/terremotosEscalaDesborde.test.ts`, `apps/frontend/tests/asistenteVozErrorPegado.test.ts` y `apps/backend/tests/test_volcanes_limite.py` (en el informe aparece con la ruta corta `tests/test_volcanes_limite.py`).

## Resumen

No encontré nada crítico ni alto. Los flujos que pediste (carga, navegación, Previsión, Mora con dictado, alertas push, celular/escritorio, encabezados) funcionan. Hay **2 hallazgos medios**, **3 bajos** y algunas observaciones. **Estado al 18/12/2026: los 5 hallazgos están resueltos, ninguno queda abierto** (H1, H2, H3 y H5 con #220; H4 con #218 y #219).

| # | Sev. | Hallazgo | Dónde |
|---|------|----------|-------|
| H1 | **Media** · **Resuelto** | `/terremotos` en escritorio ≥ 1089 px se puede scrollear de costado (página 1469 px en ventana de 1280 px). **Reproducible en producción.** **Resuelto el 18/12/2026 con #220.** | `MagnitudeScaleBar.tsx:94-108` |
| H2 | **Media** · **Resuelto** | El "?" de la cota de nieve explica el concepto solo con `title`: en el celular no hace nada y con teclado no se puede enfocar. **Resuelto el 18/12/2026 con #220.** | `DayArc.tsx:164-181` |
| H3 | Baja · **Resuelto** | Tras un error de dictado, la línea roja "No tengo permiso para usar el micrófono…" queda pegada aunque la persona después escriba y reciba respuesta. **Resuelto el 18/12/2026 con #220.** | `useDictado.ts` / `voz.ts` (`abortar`) |
| H4 | Baja · **Resuelto** | El menú de dos filas se mueve solo todo el tiempo (JS, `requestAnimationFrame`); se frena únicamente con foco de teclado o con `prefers-reduced-motion`. Sin botón de pausa (WCAG 2.2.2). **Resuelto el 18/12/2026 con #218 y #219: las dos filas se reemplazaron por un menú quieto y se borró `InfiniteNavRail.tsx`.** | `InfiniteNavRail.tsx` (borrado) |
| H5 | Baja · **Resuelto** | `GET /api/volcanes` (badge del menú) corre en **cada carga de página** y el backend lo limita a 10/min por IP: 16 respuestas 429 en mi barrido (50 cargas en pocos minutos). Un usuario normal no lo alcanza, pero IPs compartidas (CGNAT, oficina) sí podrían. **Resuelto el 18/12/2026 con #220.** | `App.tsx` `useNavTools`, `volcanes.py:30` |
| O1 | Info | Terremotos: warning de MapLibre `Image "circle-11" could not be loaded` y chunk de **1,06 MB** (283 kB gzip). | build / mapa |

---

## Hallazgos (detalle)

### H1 — Desborde horizontal en `/terremotos` (escritorio) — Media — RESUELTO

**Resolución (18/12/2026, #220, commit 04c2aa8):** el marcador de `MagnitudeScaleBar` se posiciona con `left` sobre una caja de ancho 0, en vez de una caja de 100 % movida con `translateX(%)`; ya no sobresale de la barra. El test rojo `tests/hallazgos/terremotos-desborde.e2e.ts` ahora pasa (desktop y mobile).

Descripción original:

- **Flujo:** Terremotos, ventana ancha.
- **Reproducir (producción, solo lectura):**
  ```powershell
  node auditoria-evidencia/scripts/ovf2.mjs
  ```
  (abre `/terremotos` a 1280×800, espera 7 s y mide `document.documentElement.scrollWidth`.)
- **Esperado:** `scrollWidth == clientWidth` (1280), sin scroll lateral.
- **Pasó:** `scrollWidth = 1469`. A 1024 px y a 375 px da 1024 y 375 (OK). Ocurre 1–3 s después de cargar, cuando llegan los datos y aparece el marcador de la escala.
- **Causa (leyendo el código):** el marcador de `MagnitudeScaleBar` es un `div` `position:absolute; width:100%` movido con `translateX(<nivel>%)`. Su caja termina hasta un ancho de barra más allá de la barra. `<main>` solo recorta con `max-[1088px]:overflow-x-clip`, así que por encima de 1088 px nada lo corta y el `div` agranda la página. Cuanto más alta la magnitud activa, peor (índice máximo ⇒ ~2× el ancho de la barra).
- **Evidencia:** `auditoria-evidencia/terremotos-desktop-1280.png`; el elemento culpable según el script: `div.motion-safe:[transition:transform_0.6s…] L=535 R=1469 pos=absolute`.
- **Test que lo reproduce (rojo a propósito):** `tests/hallazgos/terremotos-desborde.e2e.ts` → `expected 1469 to be less than or equal to 1280`.
- **Idea de arreglo (no aplicada):** posicionar el punto con `left: calc(<nivel>% )` en vez de trasladar un contenedor de 100 %, o `overflow-x: clip` en el contenedor de la barra.

### H2 — Ayuda "?" de la cota de nieve inalcanzable — Media (accesibilidad) — RESUELTO

**Resolución (18/12/2026, #220, commit 04c2aa8):** el "?" de `DayArc` pasó a ser un botón de 24×24 px, enfocable con teclado, con `aria-expanded`, que muestra el texto de ayuda en pantalla al tocarlo o con Enter. El test rojo `tests/hallazgos/cota-ayuda.e2e.ts` ahora pasa (desktop y mobile). **Falta probarlo por táctil en un teléfono real.**

Descripción original:

- **Flujo:** Previsión → "Más detalle: sol, luna y modelos" → "❄️ Cota 3.756 m **?**".
- **Reproducir:** en celular (375×812) tocar el "?". Con teclado, `Tab` hasta el "?".
- **Esperado:** aparece el texto "Cota de nieve: altura aproximada sobre el nivel del mar a partir de la cual puede nevar…".
- **Pasó:** no pasa nada al tocar; con teclado no recibe foco. Es un `<span title=… aria-label=…>` sin `role` ni `tabindex` (verificado en producción: `SPAN tabindex=null`). Además mide 16×20 px (el `width:20px` se achica por flex).
- **Test:** `tests/hallazgos/cota-ayuda.e2e.ts` → `expected false to be true` (foco).
- **Nota:** #215 ya se ocupó de que la burbuja "Volver al inicio" no tape el "?"; el problema es que el "?" en sí no sirve donde más se usa (celular).

### H3 — Error de micrófono pegado — Baja — RESUELTO

**Resolución (18/12/2026, #220, commit 7bbb72f):** `useDictado` limpia el error de dictado al enviar una pregunta (`cancelar()` ahora también borra el último error). El test rojo `tests/hallazgos/voz-error-pegado.e2e.ts` ahora pasa (desktop y mobile).

Descripción original:

- **Reproducir (local con micrófono falso, ver `tests/support/mocks.ts`):** abrir Mora → aceptar aviso → "Hablar" → error `not-allowed` → escribir una pregunta → "Preguntar".
- **Esperado:** al responder, la línea de error de voz desaparece.
- **Pasó:** la respuesta se muestra y debajo sigue "No tengo permiso para usar el micrófono. Activalo en tu navegador o escribí tu pregunta." `useDictado` solo limpia `error` en `alEmpezar`; `abortar()` sale temprano si no hay sesión activa (`voz.ts`, `crearDictado`).
- **Evidencia:** `auditoria-evidencia/mora-error-de-voz-pegado-mobile.png`.
- **Test:** `tests/hallazgos/voz-error-pegado.e2e.ts` (rojo a propósito).
- **Ojo:** esto es **distinto** de #217 (que arregló que "Te escucho…" quede pegado; eso sigue andando, ver `tests/mora.e2e.ts` → "a dictation error ends the session…").

### H4 — Menú que se mueve solo — Baja (accesibilidad) — RESUELTO

**Resolución (18/12/2026):** en vez de un botón de pausa se sacaron las dos filas animadas del encabezado y se puso un botón "Menú" que abre un panel quieto con las 17 herramientas agrupadas (#218); `InfiniteNavRail.tsx` y el código que solo él usaba se borraron en #219; la única animación es una caída de 180 ms al abrir el panel y no corre con `prefers-reduced-motion`; falta verificar con teléfono real y lector de pantalla.

Descripción original:

- `InfiniteNavRail` mueve las dos filas a 0,32 px/frame (~19 px/s) sin parar. Se detiene con foco de teclado y con `prefers-reduced-motion: reduce`; con mouse/táctil no hay pausa ni botón. WCAG 2.2.2 pide un mecanismo de pausa para contenido que se mueve más de 5 s.
- Efecto práctico visto en el runner: las pruebas automáticas fallaban con `element is not stable` al tocar un chip hasta que se emuló `reduced-motion` (ver `MOVIMIENTO_REDUCIDO` en `tests/support/mocks.ts`). Para una persona la velocidad es baja, pero el objetivo táctil se desplaza mientras se apunta.

### H5 — `/api/volcanes` en cada carga + límite 10/min — Baja — RESUELTO

**Resolución (18/12/2026, #220, commit a5c2cbf):** el límite de `/api/volcanes` subió de 10 a 30 por minuto por IP, igual que el resto de los endpoints de datos (la respuesta ya se cachea 2 horas, así que el límite no protegía al proveedor). Lo cubre un test de backend nuevo (`tests/test_volcanes_limite.py`); no había test rojo en `tests/hallazgos/` para este hallazgo.

Descripción original:

- En el barrido de producción (26 rutas × 2 viewports, ~50 cargas) 16 respuestas fueron `429` para `GET /api/volcanes`. La UI no se rompe (el badge simplemente no aparece), pero cada carga completa de cualquier pantalla dispara esa llamada; el límite es por IP (`volcanes.py:30`, `10/minute`).
- Riesgo real: bajo; sube con muchas personas detrás de la misma IP. Una alternativa es cachear/compartir el resultado o subir el límite de ese GET (liviano).

### O1 — Terremotos: peso y warning — Info

- `Terremotos-*.js` = 1.060 kB (283 kB gzip): carga MapLibre en la pantalla. Es lazy (no pesa en el resto).
- Consola: `Image "circle-11" could not be loaded` (el estilo del mapa referencia un ícono que no está en el sprite). Cosmético.

---

## Lo que anda bien (verificado)

- **Mora en producción (solo lectura):** la burbuja aparece cuando se resuelve el banner de cookies, el aviso "Antes de preguntar" se muestra primero, el contador funciona, **el botón del micrófono aparece con `SpeechRecognition`** y **no aparece sin él** (probado quitando ambos constructores). `document.featurePolicy.allowsFeature('microphone')` da `true` → **`Permissions-Policy: microphone=(self)` funciona**. 0 errores de consola, 0 POST.
- **Mora (local, red simulada, 25 tests × 2 viewports):** abrir/cerrar (botón y Escape devuelven el foco a la burbuja), aviso recordado tras recargar, validación (vacía / 301 caracteres), contador por *code points* (😀×300 = 300/300), Enter envía y Shift+Enter no, cuerpo del POST con solo `pregunta/pagina/lat/lon` y coordenadas redondeadas a 2 decimales, las 9 respuestas de error (cupo diario, ritmo, en curso, 503, 404, 422, 200 malformado, 500, caída de red) con texto en voseo, sin códigos HTTP y con el botón "Esperá N" correcto, respuestas rápidas solo cuando el modelo no pudo responder, sheet modal en celular y tarjeta flotante en escritorio, dictado (resultado al campo sin enviar, recorte a 300, liberar el micrófono al cerrar o enviar, error termina la sesión).
- **Layout de Mora:** respuesta larga (con URL de 120 caracteres sin cortes) no desborda a 375, 320 ni 1280; a 320×568 el panel hace scroll interno.
- **Alertas push (fake de PushManager/SW, backend simulado):** activar manda `{endpoint, keys{p256dh,auth}, zona, lluvia:false}`, estado "Avisos activados para Buenos Aires.", desactivar llama a `/baja` y desuscribe, error del servidor limpia la suscripción local, permiso bloqueado y navegador sin push muestran el mensaje correcto.
- **Navegación:** 10 pantallas abren por URL con título y `h1` propios; redirects (`/previsión`, `/sensacion-termica`, `/lavar-coche`); 404 "Visibilidad Nula"; skip link mueve el foco a `<main>` sin tocar la URL (en producción el primer `Tab` cae en "Saltar al contenido").
- **Previsión:** 7 días con "uno abierto a la vez", arco sol/luna plegado con cota, selector de modelo, burbuja "Volver al inicio" (oculta arriba, aparece al scrollear, vuelve a 0).
- **Altitud de densidad:** formulario vacío nombra los campos y enfoca el primero; con el servidor caído muestra la estimación local rotulada + "El servidor no respondió."
- **Encabezados / CORS:** `Permissions-Policy: geolocation=(self), camera=(), microphone=(self), payment=()`; CSP sin comodines en `connect-src`; `X-Frame-Options: DENY`; `sw.js` con `no-cache` y `application/javascript`. En 52 cargas de producción **cero violaciones de CSP**. CORS del backend: `Origin: https://skypulse-ar.vercel.app` ⇒ permitido; `https://evil.example` ⇒ 400 sin `Access-Control-Allow-Origin`.
- **Sin desborde horizontal** en 21 pantallas a 320 px y a 375 px (local) y en las 26 rutas en producción a 375 px (salvo H1 a 1280).
- **Línea base:** `node --test` en `apps/frontend` = **2099 pruebas, 0 fallas**; `npm run build` OK (solo el aviso de chunks > 500 kB, O1).

## Qué se cubrió y qué no

| Cubierto | Cómo |
|---|---|
| Carga inicial, 26 rutas × (375×812 táctil, 1280×800), consola/red/CSP/CORS | Producción, solo `GET` (`auditoria-evidencia/scripts/crawl.mjs`, resultado en `crawl-produccion-report.json`) |
| Mora completo (UI, errores, validación, dictado) | Local + red simulada + micrófono falso; y en producción lo que no gasta cuota |
| Alertas push | Local con fake de Push/SW |
| Previsión, cota de nieve, aeronáutica (densidad) | Local hermético |
| Encabezados de seguridad | `vercel.json` + cabeceras vivas |

| **No** cubierto | Por qué |
|---|---|
| Dictado real con micrófono y el prompt de permiso del navegador | Sin hardware/permiso en headless; solo se verificó la política (`allowsFeature`) y la lógica con un `SpeechRecognition` falso. Chromium headless real quedó "escuchando" sin error. **Falta probar en Chrome Android, Safari iOS y Chrome escritorio reales.** |
| Respuestas reales del modelo de Mora, cupo diario real (20/día) | Regla dura: no gastar cuota. Todo simulado. |
| Push real (registro del SW, FCM/APNs, mostrar/clic de la notificación) | Regla dura: no suscribir ni disparar. Se leyó `sw.js` y se verificó cómo se sirve. |
| Teclado en pantalla (el panel se levanta con `visualViewport`), gestos táctiles reales, iOS/Safari/Firefox | Solo Chromium con emulación; sin dispositivos. |
| Camino "aceptar cookies" (GTM/Vercel Analytics) | Enviaría datos a Google/Vercel; se evitó. Quedan sin verificar los hosts que GTM cargaría frente a la CSP. |
| Geolocalización concedida ("Usar mi ubicación") | Solo se vio el camino "permiso denegado". |
| Lógica de negocio de tender-ropa, lavar-auto, hacer-deporte, niebla, incendios, nubes, lluvias, desastres, radar, METAR/TAF, cizalladura | Se verificó que cargan sin errores en 2 viewports; no se probaron sus cálculos. |
| Backend | Solo se leyeron `asistente.py`, `rate_limit.py`, CORS y límites; no se auditó. |
| Build de producción | Los tests corren contra el dev server de Vite (no `vite preview`), así que no detectan diferencias de minificado/chunks. |

## Tests nuevos (raíz del worktree, sin commitear)

```
e2e.config.ts                         # 2 targets: desktop 1280×800 y mobile 375×812; levanta Vite en :5199
e2e.hallazgos.config.ts               # solo tests/hallazgos (fallan a propósito)
tests/support/mocks.ts                # API simulada, SpeechRecognition falso, Push/SW falsos
tests/fixtures/*.json                 # respuestas reales de producción (GET), para tests herméticos
tests/mora.e2e.ts                     # 25 tests
tests/alertas.e2e.ts                  # 7
tests/navegacion.e2e.ts               # 17
tests/prevision.e2e.ts                # 6
tests/aeronautica.e2e.ts              # 2
tests/seguridad.e2e.ts                # 4 (lee apps/frontend/vercel.json)
tests/hallazgos/*.e2e.ts              # 3 archivos = H1, H2, H3
```

Resultado de la corrida final: **12 archivos, 122 tests, 122 verdes** (61 × 2 targets). Hallazgos: **6 rojos esperados** (3 × 2 targets). No usan modelo ni claves (no hay `agent.*`), no tocan la red real (todo `https://**` se aborta; `/api/**` lo responde el test) y no usan `.env*`.

## Comandos para reproducir

```powershell
# Línea base (apps/frontend)
cd apps/frontend ; pnpm install --frozen-lockfile
node --test                      # 2099 pass, 0 fail
npm run build

# Raíz del repo
npm install                      # e2e, @e2e-dev/web, ai, zod (ya están en package.json)
npx @e2e-dev/web install chromium
npx e2e run --reporter list --workers 4                       # suite (levanta Vite en :5199 con las flags públicas)
npx e2e run --target mobile --reporter list --workers 4       # solo celular
npx e2e run --config e2e.hallazgos.config.ts --reporter list  # hallazgos H1–H3 (rojos hasta arreglar)
```

Notas del entorno: el Vite de la prueba usa el puerto **5199** (el 5173 era de otra sesión). Las banderas `VITE_ASISTENTE_VISIBLE`, `VITE_ALERTAS_VISIBLE` y una clave VAPID **de mentira** (pública, 65 bytes) van en `e2e.config.ts`; ninguna clave real. En escritorio la suite tarda ~12 min en la primera pasada (el fondo WebGL `Threads` pesa en Chromium sin GPU); en celular ~2 min.

Barridos de solo lectura en producción: `auditoria-evidencia/scripts/` (`crawl.mjs`, `ovf2.mjs`, `prodmora.mjs`, `prodcheck.mjs`; usan `playwright-core` del worktree). Evidencia: `auditoria-evidencia/*.png`.

## Notas

- Producción **sí** tiene Mora y la campana de alertas visibles (en mi primer barrido parecía que no: la burbuja se esconde mientras el banner de cookies está abierto).
- En `Terremotos` / `/api/volcanes`, mi barrido de ~50 cargas en pocos minutos fue lo que disparó los 429; no quedó nada persistente.
- `package-lock.json` raíz: `npm install` le cambió el campo `name`; lo revertí. No hay cambios en `apps/`.
