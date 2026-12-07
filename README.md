# SkyPulse (monorepo)

Panel visual meteorológico híbrido + sistema de generación de historias meteorológicas.

---

## Qué es

SkyPulse combina:

- visualización de datos meteorológicos
- interpretación simplificada
- generación de contenido narrativo basado en fenómenos naturales

No es solo un panel.

Es un sistema orientado a responder:

> qué está pasando y qué debería hacer el usuario

---

## Objetivo del sistema

Transformar datos meteorológicos en información accionable.

Esto implica:

- reducir complejidad técnica
- traducir modelos en lenguaje claro
- generar contenido consistente

---

## Módulos principales

- módulo de **historias meteorológicas** (usuario general)
- módulo **aeronáutico** (METAR / SPECI / TAF)
- módulo de **desastres naturales mundiales** (impacto global)

Todos usan el mismo concepto de salida: tarjetas breves orientadas a decisiones.

---

## Formato de salida — Historias meteorológicas

Generar contenido estructurado a partir de fenómenos como:

- nubes (principal)
- tormentas
- frentes
- cambios de presión

Cada historia debe seguir una estructura fija:

[Nombre del fenómeno]

Cómo se ve:
Descripción visual simple.

Qué significa:
Interpretación meteorológica.

Contexto:
Cuándo aparece o qué indica en evolución del clima.

Decisión:
Acción concreta para el usuario.

---

# SkyPulse — Módulo Aeronáutico (METAR / SPECI / TAF)

Extensión del sistema orientada a **interpretación operativa para seguridad**.

El objetivo no es enseñar teoría aeronáutica completa.  
Es traducir reportes en **riesgo + decisión clara**.

---

## Propósito

Integrar datos aeronáuticos en el mismo formato del sistema:

- interpretar condiciones reales (METAR / SPECI)
- anticipar evolución (TAF)
- traducir a impacto operativo
- generar acción concreta

---

## Tipos de reportes

### METAR

Reporte meteorológico rutinario de aeródromo.

- frecuencia: cada 30–60 min
- representa condiciones actuales

Uso principal:

- evaluar condiciones reales antes de operar

---

### SPECI

Reporte especial cuando hay cambios significativos.

Se emite cuando:

- empeora visibilidad
- cambia viento bruscamente
- aparecen fenómenos peligrosos

Uso principal:

- detectar deterioro rápido

---

### TAF

Pronóstico de aeródromo.

- rango: 9 a 30 horas
- incluye evolución temporal

Uso principal:

- planificación de vuelo

---

## Variables críticas (lo que importa de verdad)

El agente debe enfocarse en:

### Viento

- dirección y velocidad
- ráfagas (G)

Impacto:

- despegue / aterrizaje
- crosswind

---

### Visibilidad

- medida en metros

Impacto:

- operaciones VFR / IFR
- seguridad en rodaje

---

### Techo de nubes

- capas: FEW / SCT / BKN / OVC
- altura en pies

Impacto:

- mínimos operativos
- tipo de vuelo permitido

---

### Fenómenos

Ejemplos:

- TS (tormenta)
- RA (lluvia)
- FG (niebla)
- GR (granizo)

Impacto:

- riesgo directo

---

### Presión (QNH)

- afecta altimetría

---

## Interpretación simplificada (clave del sistema)

El agente NO debe devolver el METAR crudo.

Debe hacer:

1. parseo
2. interpretación
3. traducción a riesgo
4. acción

---

## Formato de salida (adaptado a SkyPulse)

Cómo se ve:
[condición observable]

Qué significa:
[impacto operativo]

Acción:
[decisión concreta]

---

## Ejemplo 1 — METAR

Entrada:

SACO 121200Z 18015G25KT 2000 TSRA BKN020 OVC040 18/16 Q1013

Salida:

Tormenta en aeródromo: Riesgo alto  

Cómo se ve:  
Tormenta con lluvia. Viento con ráfagas fuertes.  

Qué significa:  
Condiciones peligrosas para despegue y aterrizaje.  

Acción:  
Evitar operación o demorar salida.  

---

## Ejemplo 2 — Baja visibilidad

Entrada:

SAEZ 121000Z 00000KT 0500 FG OVC002 12/11 Q1020

Salida:

Niebla densa: Condición crítica  

Cómo se ve:  
Visibilidad muy baja. Cielo completamente cubierto.  

Qué significa:  
Operaciones limitadas o imposibles en VFR.  

Acción:  
No operar sin condiciones IFR habilitadas.  

---

## Ejemplo 3 — TAF

Entrada:

TAF SACO 121100Z 1212/1312 18010KT 9999 SCT030
TEMPO 1215/1220 3000 TSRA

Salida:

Tormentas previstas: Riesgo intermitente  

Cómo se ve:  
Condiciones estables con tormentas temporales.  

Qué significa:  
Ventanas de inestabilidad durante el período.  

Acción:  
Planificar evitando horas críticas.  

---

## Reglas del agente

### Qué hacer

- simplificar sin perder seguridad
- priorizar riesgo sobre detalle
- detectar condiciones críticas

### Qué evitar

- devolver códigos sin interpretar
- explicaciones largas
- lenguaje excesivamente técnico
- ignorar fenómenos peligrosos

---

## Niveles de riesgo (interno)

El agente debe clasificar implícitamente:

- bajo
- moderado
- alto
- crítico

Esto impacta:

- etiqueta
- acción

---

## Fenómenos críticos (prioridad alta)

Si aparecen, escalar riesgo automáticamente:

- TS (tormenta)
- +TSRA (tormenta fuerte)
- FG (niebla)
- GR (granizo)
- GxxKT (ráfagas fuertes)
- visibilidad < 3000 m
- techo < 1000 ft

---

## Principio de seguridad

Si hay duda:

→ el agente debe ser conservador

---

## Integración con SkyPulse

Este módulo alimenta el mismo sistema visual:

- genera tarjetas
- mantiene formato corto
- agrega valor operativo

---

## Resultado esperado

El usuario no necesita entender METAR.

Solo necesita saber:

- si puede operar
- qué tan riesgoso es
- qué hacer

---

Este módulo convierte datos aeronáuticos en decisiones simples alineadas con seguridad operacional.

---

## Rol del agente

El agente no genera contenido libre.

Flujo:

1. recibe fenómeno
2. consulta fuente o base interna
3. genera salida estructurada
4. adapta lenguaje

---

## Restricciones de diseño

- lenguaje simple
- máximo 4 bloques
- cada bloque breve (2–3 líneas)
- siempre incluir decisión
- evitar ambigüedad

---

## Estado del sistema (marzo 2026)

### Funciona

- API operativa en Render
- endpoint de salud: `/api/v1/health`
- Windy como fuente principal
- seguridad HTTP (CSP, Permissions-Policy)
- rutas protegidas con API key
- `/api/v1/metrics` protegido
- rutas debug controladas por flag
- carga paralela en frontend (Promise.all)

---

### Problemas detectados

- cold start en Render (latencia alta)
- complejidad por múltiples fuentes
- API key expuesta en frontend
- build lento por dependencias mezcladas
- logs ruidosos
- integración WRF-SMN inestable (dependencia `h5py`)

---

## Despliegue


| Capa     | Plataforma | Notas                      |
| -------- | ---------- | -------------------------- |
| Frontend | Vercel     | conectado al repo          |
| Backend  | Render     | `uvicorn` desde `apps/api` |


---

## Variables de entorno críticas

Solo nombres (no incluir valores):


| Variable                       | Uso                   |
| ------------------------------ | --------------------- |
| `VALID_API_KEYS`               | autenticación API     |
| `WINDY_POINT_FORECAST_API_KEY` | acceso a Windy        |
| `WRF_SMN_ENABLED`              | activar WRF           |
| `ENABLE_DEBUG_ROUTES`          | rutas de debug        |
| `RISK_AGENTS_ENABLED`          | agentes en background |
| credenciales AWS               | acceso S3 si aplica   |


Ver detalle completo en `apps/api/README.md`

---

## Reglas para nuevas iteraciones

### 1. Un solo proveedor en v1

Evitar múltiples fuentes hasta estabilizar producto.

### 2. Sin fusión de modelos

No mezclar Windy + WRF en etapas tempranas.

### 3. Backend mínimo

Usar backend solo para:

- proxy de claves
- rate limiting
- seguridad

### 4. Separación de dependencias

Mantener:

- `requirements-prod.txt`
- sin herramientas de desarrollo en producción

### 5. Secretos fuera del frontend

Nunca exponer claves sensibles en el bundle.

---

## Módulo: Desastres Naturales Mundiales

7 eventos de impacto global con datos históricos verificados, curiosidades y fuentes oficiales de seguimiento en tiempo real.

**Formato extendido (6 bloques):** incluye Dato histórico, Curiosidad y URLs oficiales además de los 3 bloques base.

**Fenómenos cubiertos:** Terremotos · Inundaciones · Tornados · Huracanes · Incendios · Tsunamis · Micro tsunamis

**Catálogo completo:** [`CATALOG_desastres.md`](./CATALOG_desastres.md)

**Fuentes oficiales utilizadas:** USGS · NOAA · Copernicus EMS · NASA FIRMS · GWIS · Pacific Tsunami Warning Center

---

## Dirección del proyecto

SkyPulse evoluciona hacia:

- motor de interpretación meteorológica y de desastres naturales
- sistema narrativo basado en fenómenos
- interfaz orientada a decisiones rápidas

---

## Estrategia de generación de contenido

Opciones:

### A. Plantillas (recomendado v1)

- contenido predefinido por fenómeno
- bajo costo y alta consistencia

### B. LLM

- flexible
- mayor costo y menor control

### C. Híbrido (objetivo)

- base estructurada + variaciones dinámicas

---

## Documentación adicional

- `docs/auditorias/`
- `apps/api/README.md`

