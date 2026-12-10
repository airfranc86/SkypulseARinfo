# SkyPulse AR

**Meteorología que se entiende y se usa.**

SkyPulse traduce datos del clima y de fenómenos naturales de Argentina en una respuesta concreta: qué está pasando y qué conviene hacer.

**[Abrir la aplicación](https://skypulse-ar.vercel.app)**

## Qué ofrece

| Área | Herramientas |
|---|---|
| Pronóstico | Condiciones actuales, detalle por hora y 7 días |
| Decisiones diarias | Tender la ropa, lavar el auto, hacer deporte, cota de nieve |
| Riesgos | Terremotos, volcanes, incendios, niebla, avisos oficiales del SMN |
| Aeronáutica | METAR y TAF explicados, altitud de densidad, cizalladura |
| Mapas | Mapa de presión (isobaras) y radar |
| Alertas | Notificaciones push de tormentas por ciudad |
| Para aprender | Guías de nubes, lluvias y desastres naturales |

## Cómo funciona

```mermaid
flowchart LR
    U["Navegador / PWA"] --> F["Frontend<br/>React · Vercel"]
    F --> B["API<br/>FastAPI · Render"]
    B --> S["Fuentes externas<br/>Open-Meteo · SMN · AWC · USGS · ..."]
    B <--> R[("Upstash Redis")]
    G["GitHub Actions"] -->|"isobaras"| P["GitHub Pages"]
    P --> F
```

- El **backend** consulta las fuentes, las guarda en caché y devuelve la información ya interpretada.
- Si una fuente falla, sirve la última copia disponible y la marca como desactualizada. Si no tiene datos, responde con un error: nunca inventa un pronóstico.
- El **mapa de presión** se genera aparte, con un workflow de GitHub Actions que publica en GitHub Pages.

## Tecnologías

| Parte | Stack |
|---|---|
| Frontend | React 19, TypeScript, Vite, TanStack Query, Tailwind CSS, Leaflet |
| Backend | Python 3.12, FastAPI, Pydantic, httpx |
| Infraestructura | Vercel, Render, Upstash (Redis y QStash), GitHub Actions y Pages |

## Correr en local

Requisitos: [uv](https://docs.astral.sh/uv/), Node.js y [pnpm](https://pnpm.io/).

### Backend

Desde `apps/backend`:

```bash
uv run --no-project --python 3.12 --with-requirements requirements.txt uvicorn app.main:app --reload --port 8000
```

La documentación interactiva de la API queda en `http://localhost:8000/docs`.

### Frontend

Desde `apps/frontend`:

```bash
pnpm install
pnpm dev
```

El servidor de desarrollo redirige `/api` a `http://localhost:8000`.

### Variables de entorno

Para lo básico no hace falta ninguna clave. Algunas funciones las necesitan; los nombres están en [`apps/backend/render.yaml`](apps/backend/render.yaml) y [`apps/backend/app/core/config.py`](apps/backend/app/core/config.py).

Las claves van solo en el backend y nunca se suben al repositorio. En el frontend, todo lo que empieza con `VITE_` es público.

## Pruebas

Backend, desde `apps/backend`:

```bash
uv run --no-project --python 3.12 --with-requirements requirements.txt --with-requirements requirements-dev.txt pytest
```

Frontend, desde `apps/frontend`:

```bash
pnpm test
pnpm build
```

## Estructura

```text
apps/
  backend/     API FastAPI (routers, services, schemas, core) y sus pruebas
  frontend/    Aplicación React (pages, components, hooks, lib) y sus pruebas
scripts/
  isobaras/    Genera los datos del mapa de presión
docs/adr/      Decisiones de arquitectura
```

## Fuentes de datos

| Fuente | Uso |
|---|---|
| [Open-Meteo](https://open-meteo.com/) | Pronóstico (modelos GFS y ECMWF) |
| [Servicio Meteorológico Nacional](https://www.smn.gob.ar/) | Avisos oficiales |
| [Aviation Weather Center (NOAA)](https://aviationweather.gov/) y [CheckWX](https://www.checkwx.com/) | METAR y TAF |
| [NOAA GFS](https://www.ncei.noaa.gov/products/weather-climate-models/global-forecast) | Mapa de presión |
| [USGS](https://earthquake.usgs.gov/) y [EMSC](https://www.seismicportal.eu/) | Sismos |
| [OAVV (SEGEMAR)](https://oavv.segemar.gob.ar/) | Actividad volcánica |

## Aviso

SkyPulse es informativo. Ante una emergencia, seguí las indicaciones de los organismos oficiales. La sección aeronáutica no reemplaza el briefing meteorológico oficial previo a un vuelo.
