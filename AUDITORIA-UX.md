# Auditoría UX/UI de SkyPulse AR

- **Fecha:** 2026-12-31 (madrugada, hora argentina) · **Base:** `main` @ `9a38d71`
- **Alcance:** producción (`https://skypulse-ar.vercel.app`), 21 pantallas y la 404, en celular (375×812) y escritorio (1280×800). Se midió sin tocar el código de la app.
- **Estado: auditoría cerrada (31/12/2026):** los 25 hallazgos están resueltos y publicados en producción (PR #239 a #242).
- **No está probada con usuarios:** la prueba con 5 personas se canceló. La reemplaza un recorrido automático, que mide pasos pero no comprensión.
- **Público prioritario:** persona común, en el celular y apurada (decisión del dueño del producto).
- **Qué no repite:** lo funcional que ya cubrió [`AUDITORIA-E2E.md`](AUDITORIA-E2E.md) el 18/12/2026.

## Resumen

| Gravedad | Cantidad | Qué significa |
|---|---|---|
| Crítica | 2 | Puede llevar a una mala decisión ante un riesgo |
| Mayor | 13 | La persona desconfía, se equivoca o se traba |
| Accesibilidad | 4 | Incumple un criterio de WCAG 2.2 o se acerca al límite |
| Nota | 6 | Real, de bajo impacto |

La base técnica es sólida: 22 rutas sin errores de consola, sin pedidos fallidos y sin desborde lateral. Los problemas están en **qué se destaca y qué se dice**: un sismo fuerte queda escondido, el puntaje de deporte casi no reacciona al calor y dos pantallas dan números distintos para el mismo día.

## Hallazgos

El paso indica cuándo se corrige: **2** = corregir errores, **3** = pulir y reordenar. Los cálculos (U02, U05 y U06) se sumaron al paso 2 con la autorización del dueño. Cada hallazgo describe lo que se midió **antes** de corregir.

| # | Gravedad | Hallazgo | Paso | Estado |
|---|---|---|---|---|
| U01 | Crítica | Terremotos destaca un M 3.0 y esconde un M 6.0 | 2 | Resuelto |
| U02 | Crítica | Hacer deporte da "Bueno" con 42 °C y no puntúa el UV | 2 | Resuelto |
| U03 | Mayor | El GPS reemplaza la ciudad elegida | 2 | Resuelto |
| U04 | Mayor | El aviso de ubicación denegada reaparece en cada carga | 2 | Resuelto |
| U05 | Mayor | Dos pantallas dan máximas y vientos distintos para el mismo día | 2 | Resuelto |
| U06 | Mayor | "Buenas condiciones para tender" con 40 % de lluvia | 2 | Resuelto |
| U07 | Mayor | Desastres tiene afirmaciones dudosas y una instrucción incoherente | 2 | Resuelto |
| U08 | Mayor | "Radar" no muestra un radar ni enlaza a uno | 2 | Resuelto |
| U09 | Mayor | La guía infrarroja contradice la imagen que muestra | 2 | Resuelto |
| U10 | Mayor | Las coordenadas de los volcanes están mal escritas | 2 | Resuelto |
| U11 | Mayor | Texto demasiado chico en pantallas de riesgo | 3 | Resuelto |
| U12 | Mayor | Inicio repite tres herramientas | 3 | Resuelto |
| U13 | Mayor | Avisos explica todo antes de dejar elegir la ciudad | 3 | Resuelto |
| U14 | Mayor | Fechas y decimales en formatos distintos | 3 | Resuelto |
| U15 | Mayor | Una misma herramienta tiene varios nombres | 3 | Resuelto |
| U16 | Accesibilidad | Contraste insuficiente en 4 pantallas | 3 | Resuelto |
| U17 | Accesibilidad | 28 marcadores del mapa sin nombre | 3 | Resuelto |
| U18 | Accesibilidad | Controles más chicos que 24×24 px | 3 | Resuelto |
| U19 | Accesibilidad | Volcanes saltea un nivel de encabezado | 3 | Resuelto |
| U20 | Nota | El buscador se lee "Buscar c" | 3 | Resuelto |
| U21 | Nota | Inicio promete 7 fenómenos y hay 10 | 2 | Resuelto |
| U22 | Nota | La 404 mezcla "vos" y "tú" | 3 | Resuelto |
| U23 | Nota | Jerga interna y anglicismos a la vista | 3 | Resuelto |
| U24 | Nota | Privacidad no nombra todas las fuentes | 2 | Resuelto |
| U25 | Nota | Las 22 rutas comparten la misma descripción | 3 | Resuelto |

---

### U01 · Crítica · `/terremotos`

**La pantalla destaca un sismo menor y deja uno grave 3,5 pantallas más abajo.**

Quien entra a ver si hubo un sismo fuerte lee "M 3.0" y se va. Contradice `PRODUCT.md`: "un M6 no puede verse igual que un M2". La barra de colores sí marca el máximo, pero sin número ni texto.

```
Recuadro destacado (y = 980 px):  ÚLTIMO SISMO REGISTRADO · M 3.0 · SAN JUAN · hace 11 min
Tarjeta n.º 8      (y = 2830 px):  6.0 Mw · JUJUY, ARGENTINA · hace 16 h
API: puesto 8 de 28 → magnitude 6 · 2026-12-30T13:08:42Z · 1434 km
Regla actual (Terremotos.tsx:207): magnitud >= 4.5 y menos de 2 horas; si no, el más reciente
```

**Arreglo (ya decidido):** destacar el más fuerte de las últimas 24 h si es de M 4.5 o más, con su distancia, y el más reciente en una línea debajo. Solo pulsa si tiene menos de 2 h. Subir el recuadro a la primera pantalla.

### U02 · Crítica · `/hacer-deporte`

**El puntaje resta lo mismo a 26 °C que a 42 °C y no tiene en cuenta el UV.**

Inicio promete evaluar "UV, humedad, viento y sensación térmica", pero la función del puntaje no recibe ni el UV ni la sensación térmica. Con sensación de más de 38 °C la pantalla agrega "riesgo de golpe de calor", pero al lado de la etiqueta "Bueno".

```
score_hacer_deporte(temp, humedad, lluvia, viento), ejecutada:
  33 °C → 70 "Bueno" · "Excelentes condiciones para salir"
  40 °C → 70 "Bueno" · "Excelentes condiciones para salir"
  42 °C → 70 "Bueno" · "Excelentes condiciones para salir"
En producción, 31/12: 12:00 → 100 · 15:00 → 100 (pleno verano)
```

El título "Excelentes condiciones…" lo devuelve la API, pero la pantalla no lo muestra. El caso de 40 °C sale de ejecutar la función y leer la pantalla; no se observó en vivo. Tampoco se pudo medir el UV del mediodía, porque la auditoría fue de noche.

**Arreglo propuesto:** bajar el puntaje por tramos de calor, poner un tope con riesgo de golpe de calor y sumar el UV hora por hora. Los umbrales tienen que salir de una fuente oficial.

**Resuelto:** 32 °C o más de sensación térmica, sensación bajo cero o UV de 8 o más limitan el puntaje a 49; desde 39 °C, a 20, con el título "Calor peligroso — no hagas deporte ahora". Umbrales: índice de calor del NWS y UV "muy alto" de la OMS.

### U03 · Mayor · toda la app

**Si el GPS está permitido, reemplaza la ciudad que la persona eligió, sin avisar.**

```
Guardado antes de abrir:    Mendoza (source: "city")
GPS simulado en Córdoba →   2 de 2 cargas: guardado "Córdoba" (source: "gps")
Causa: useLocation.ts, detectLocation() corre en cada montaje
```

**Arreglo (ya decidido):** la ciudad elegida queda fija; el GPS se actualiza solo únicamente si la persona eligió GPS.

### U04 · Mayor · toda la app

**La app pide la ubicación al abrirse y repite el rechazo en cada carga.**

El aviso ocupa dos líneas del encabezado fijo, incluso si ya hay una ciudad elegida.

```
"Permiso de ubicación denegado. Buscá tu ciudad manualmente."
Con Mendoza guardada y GPS denegado: aparece en 2 de 2 cargas
```

**Arreglo (ya decidido):** pedir el permiso solo al tocar el botón. En la primera visita, "Cambiar ciudad" tiene que notarse más.

### U05 · Mayor · `/prevision`, `/tender-ropa`, `/lavar-auto`

**El mismo día tiene máximas y vientos distintos según la pantalla.**

```
Mismo lugar y mismo minuto:     jue   vie   sáb   dom   lun
Previsión, máxima (°C)          26    28    29    29    30
Ropa y auto, máxima (°C)        24    26,2  28    27    28,8

Viento del jueves:  Previsión 14 km/h · Lavar el auto 14 km/h · Secado de ropa 7 km/h
```

Lo que se ve coincide con la API, así que el origen es el backend. En la máxima, Previsión promedia GFS y ECMWF y las herramientas usan otra serie. En el viento, ropa usa el promedio del día y las demás el máximo, con el mismo ícono. `/datos` dice que "usan el mismo pronóstico horario".

**Arreglo propuesto:** una sola máxima para toda la app. En el viento alcanza con aclararlo: "7 km/h promedio".

**Resuelto:** ropa, auto y Mora usan la misma máxima que Previsión. En ropa el viento dice "promedio" y en auto "hasta".

### U06 · Mayor · `/tender-ropa`

**Recomienda tender en días con 39 % y 40 % de probabilidad de lluvia, sin advertirlo.**

```
Dom 03/01  Bueno  "Buenas condiciones para tender"  🌧 39%
Lun 04/01  Bueno  "Buenas condiciones para tender"  🌧 40%
Lavar el auto, los mismos días: "Precipitación posible"
Regla actual: la probabilidad solo pesa desde 70 %
```

**Arreglo propuesto:** cambiar el texto cuando hay lluvia posible ("Se puede, pero puede llover"). Es un cambio de texto; la fórmula puede quedar igual.

**Resuelto:** desde 30 % dice "Se puede tender, pero puede llover"; desde 70 %, "Lluvia probable — mejor otro día". Los dos casos bajan el puntaje.

### U07 · Mayor · `/desastres`

**La pantalla promete "datos históricos verificados", pero tiene afirmaciones que no cierran.**

| Texto actual | Problema |
|---|---|
| Valdivia liberó "178 megatones… más que la suma de todos los ensayos nucleares" | Las estimaciones consultadas para los ensayos van de unos 500 a 630 megatones ([CISAC, Stanford](https://cisac.fsi.stanford.edu/node/35995)). La comparación es falsa con ese número. |
| A 35 °C con 100 % de humedad "el organismo colapsa en menos de una hora" | Las fuentes hablan de varias horas; la [Universidad de la ONU](https://unu.edu/ehs/article/what-wet-bulb-temperature-and-why-does-it-matter) menciona seis. |
| "con granizo grande, 30 segundos al aire libre pueden romper el parabrisas" | Mezcla el riesgo de la persona con el del auto, dentro de una instrucción de seguridad. |
| Erupción volcánica enlaza a "INPRES Argentina" | INPRES es el organismo de sismos. La propia app usa OAVV-SEGEMAR para volcanes. |

En Nubes hay otra frase ambigua: "Si los ves a la mañana… **guardá el paraguas** para la tarde" se puede leer como no llevarlo.

**Arreglo:** corregir o quitar cada frase, con fuente. Las demás cifras históricas de la pantalla no se verificaron una por una.

### U08 · Mayor · `/radar`

**Quien toca "Radar" espera ver si viene lluvia y encuentra una guía de seis pantallas, sin salida a un radar real.**

```
Enlaces dentro de la pantalla: 0
Alto en celular: 4923 px · "Usados juntos dan la imagen más completa"
```

**Arreglo:** agregar arriba un botón "Ver el radar del SMN" y llamarla "Cómo leer el radar".

### U09 · Mayor · `/radar`

**La explicación del infrarrojo dice lo contrario de la imagen de ejemplo.**

```
Texto de la guía:  "más blanco = nube más alta y más fría = más peligrosa"
Pie de la imagen:  "cuanto más frías y altas, más color"
```

**Arreglo:** aclarar que hay dos versiones, en grises y en color, y explicar la que se muestra.

### U10 · Mayor · `/volcanes`

**Las diez coordenadas tienen signo negativo y además "S".** Leído al pie de la letra, "-37.86° S" es latitud norte.

```
Copahue: "-37.86° S · 71.18° O"
Volcanes.tsx:75 → usa Math.abs() en la longitud, pero no en la latitud
```

**Arreglo:** usar `Math.abs()` también en la latitud y coma decimal.

### U11 · Mayor · varias pantallas

**En las pantallas de riesgo, casi la mitad o más del texto mide menos de 10 px.** WCAG no fija un mínimo; el criterio es propio: 12 px para cualquier texto que haga falta leer.

| Pantalla | Texto de menos de 12 px | De menos de 10 px | Mínimo |
|---|---|---|---|
| Volcanes | 74 % | 45 % | 8 px |
| Incendios | 64 % | 64 % | 7,7 px |
| Hacer deporte | 51 % | 0 % | 10 px |
| Nubes | 34 % | 2 % | 9,3 px |
| Radar | 30 % | 2 % | 9,9 px |
| METAR | 28 % | 1 % | 9,9 px |
| Niebla | 27 % | 3 % | 7 px |

**Arreglo:** piso de 12 px y una escala tipográfica única. Hoy METAR y Nubes usan 17 tamaños distintos; Previsión, 9.

### U12 · Mayor · `/`

**Hacer deporte, Secado de ropa y Lavar el auto aparecen dos veces, una debajo de la otra.** Los destinos repetidos alargan una pantalla que ya ocupa 4,1 pantallas de celular.

```
"¿QUÉ QUERÉS HACER HOY?"  → Hacer deporte · Secado de ropa · Lavar el auto
"PARA DECIDIR HOY"        → Previsión · Hacer deporte · Secado de ropa · Lavar el auto · Cota de nieve
```

**Arreglo:** dejar los accesos rápidos y quitar esas tres tarjetas de la lista.

### U13 · Mayor · `/alertas`

**El selector de ciudad aparece a 519 px de 812, después de dos párrafos de reglas y horarios.** El botón "Activar avisos" queda fuera de la primera pantalla.

**Arreglo:** una frase ("Te avisamos si se esperan tormentas en tu ciudad"), después el formulario y al final los horarios y detalles.

### U14 · Mayor · varias pantallas

**La misma fecha se escribe de tres formas y los decimales alternan punto y coma.**

```
31 dic (Previsión) · Jue 31/12 (Ropa) · 2026-12-31 (Lavar el auto)
"2.261 m" y "2245.8m" en la misma pantalla de Cota de nieve · "14.5 °C" · "0.0 mm" · "0.7mm"
```

En Cota de nieve es peor: el punto separa miles en un número y decimales en el otro.

**Arreglo:** una función compartida con `Intl.NumberFormat('es-AR')` y `Intl.DateTimeFormat('es-AR')`.

### U15 · Mayor · navegación

**Una misma herramienta cambia de nombre entre el menú, Inicio, la pantalla y la pestaña.**

| Menú | Inicio | Título en pantalla | Pestaña |
|---|---|---|---|
| Nubes | Catálogo del cielo | Lo que el cielo te está diciendo | Nubes |
| Secado de ropa | Secado de ropa | Secado de ropa | Tender ropa |
| Terremotos | Terremotos | Sismos en Argentina | Terremotos |
| Cizalladura / LLWS | Cizalladura del viento | Cizalladura / LLWS | Cizalladura / LLWS |

**Arreglo:** un nombre por herramienta, tomado de `toolRegistry.ts`.

### U16 · Accesibilidad · WCAG 1.4.3 (mínimo 4,5:1)

```
Niebla       3,75:1   "Niebla" (9 px) · 4,08:1 "Puede durar días enteros"
Terremotos   3,96:1   "● EMSC" · 4,04:1 "Google Maps" (9 botones) · 4,22:1 (el del M 6.0)
METAR        4,41:1   "TEMPO", "CB EN NUBES"
Radar        4,43:1   "≥ 12 km" (escritorio)
```

Casi todo viene de `#e05545` usado como texto. **Arreglo:** usar `#f06b5a`, que el código ya usa en Hacer deporte por este mismo motivo (5,5:1 sobre tarjeta), y volver a medir. Aparte, el enlace "Leaflet" del mapa de presión da 3,26:1 y viene de la librería.

### U17 · Accesibilidad · WCAG 4.1.2 · `/terremotos`

**Los 28 marcadores del mapa miden 14×14 px y no tienen nombre accesible.** La lista de abajo da la misma información, lo que reduce el impacto.

**Arreglo:** `title` y `alt` con magnitud y lugar en cada marcador, y un área táctil de 24 px.

### U18 · Accesibilidad · WCAG 2.5.8 (mínimo 24×24 px)

```
Previsión, "?" de cota de nieve    18×24 px   (el código pide 24×24; el contenedor lo achica)
Terremotos, "Ver en el mapa"       100×16 px
Terremotos, "Ver detalle (EMSC)"   105×16 px
```

El "?" figura como resuelto en H2 de la auditoría anterior, a 24×24 px. No se evaluó la excepción por espaciado del criterio. **Arreglo:** `shrink-0` en el "?" y alto mínimo de 44 px en los dos enlaces.

### U19 · Accesibilidad · WCAG 1.3.1 · `/volcanes`

**El título principal pasa de `h1` a `h3` ("Copahue").** Saltear niveles no incumple por sí solo el criterio, pero desorienta a quien navega por encabezados. **Arreglo:** usar `h2` en cada volcán.

### U20 a U25 · Notas

| # | Evidencia | Arreglo |
|---|---|---|
| U20 | El campo mide 125 px en celular y el texto "Buscar ciudad…" queda en "Buscar c" | Acortar a "Ciudad" o darle más ancho |
| U21 | Inicio: "7 fenómenos globales" · Desastres: "Diez fenómenos" (hay 10) | Corregir `toolRegistry.ts:126` |
| U22 | 404: "que **buscas**" y después "**Probá** también" | "que buscás" |
| U23 | "Caché 2h", "Caché 1 h", "Wing loading nominal", "agua supercooled", "RIESGO #1" | "Se actualiza cada 2 horas", "Carga alar", "sobreenfriada" |
| U24 | Privacidad nombra SMN, USGS, EMSC y Open-Meteo; `/datos` suma NOAA, CheckWX y OAVV-SEGEMAR | Completar la lista |
| U25 | La misma `meta description` en las 22 rutas y ninguna URL canónica | Una descripción por ruta |

## Decisión de alcance: herramientas retiradas

Pedido por el dueño del producto y **confirmado el 31/12/2026**: sacar lo que solo serviría, a futuro, para una escuela de aviación.

| Herramienta | Decisión | Qué salió |
|---|---|---|
| Mapa de presión (isobaras), `/mapa` | Eliminada | Pantalla, `scripts/isobaras/` y el workflow `isobaras.yml`, que corría cada 20 minutos |
| Cizalladura, `/cizalladura` | Eliminada | Pantalla, cálculo del backend y sus tests |
| Altitud de densidad, `/altitud-de-densidad` | Eliminada | Pantalla, cálculo del backend y sus tests |

METAR se queda. Las direcciones viejas muestran la página 404. Mora sigue explicando qué es una isobara, porque es un término general.

**Cómo recuperarlas:** todo el código está en el commit `9a38d71` de `main`. Si aparece la escuela de aviación, se restaura desde ahí.

**Queda a mano:** la última copia del mapa sigue publicada en GitHub Pages hasta que se apague desde la configuración del repositorio.

Dejan de aplicar la fila de Cizalladura en U15, el enlace "Leaflet" del mapa en U16 y "Wing loading" en U23.

## Lo que funciona y no hay que tocar

- **Estabilidad:** 0 errores de consola y 0 pedidos fallidos en 22 rutas; 0 px de desborde lateral en las 44 combinaciones de ruta y tamaño.
- **Contraste:** 16 de 22 rutas sin ninguna falla. El texto principal supera el mínimo con holgura.
- **Respuesta directa:** Inicio contesta en la primera pantalla: "Sin lluvia prevista hoy ni mañana".
- **Teclado:** hay "Saltar al contenido" y 30 de los 37 controles recorridos muestran un contorno de foco; los otros 7 son campos y botones que usan sombra o borde, y no se midieron.
- **Honestidad de los datos:** fuente, hora y "no es un aviso oficial" a la vista. Es un diferencial del producto.
- **Identidad:** azul noche, dorado y Playfair Display se reconocen y son coherentes en las pantallas principales.
- **La tarjeta del M 6.0** ya usa fondo rojo y brillo. El problema es su lugar, no su estilo.

## Resultado del paso 3

Medido con el mismo script, los mismos datos y las mismas pantallas, a 390 px de ancho, antes y después.

| Qué | Antes | Después |
|---|---|---|
| Texto de menos de 12 px | Hasta 57 % (Volcanes); 33 % en Incendios y Nubes | 0 % en las 20 pantallas |
| Pantallas con contraste menor a 4,5:1 | 5 | 0 (ver excepciones) |
| Marcadores del mapa sin nombre | 28, de 14×14 px | 0, de 24×24 px |
| Botón "?" de la cota de nieve | 20×24 px | 24×24 px |
| Alto de Inicio | 3,5 pantallas | 3,1 pantallas |
| Selector de ciudad en Avisos | a 467 px | a 309 px |
| Botón "Activar avisos" | a 901 px, fuera de la primera pantalla | a 744 px |
| Buscador a 320 px | "Buscar ci" | "Ciudad", completo |
| Descripciones para buscadores | 1 para todas | 1 por pantalla, con su dirección canónica |

**Excepciones de contraste:** "Activar avisos" da 3,79:1 mientras está deshabilitado, caso que WCAG exime, y el "404" gigante es decorativo. A 1280 px el resultado es el mismo.

**Recorrido de las tres tareas** (primera visita, sin aceptar cookies, 390×664 px útiles, eligiendo la ciudad):

| Tarea | Toques | Dónde queda la respuesta |
|---|---|---|
| ¿Va a llover mañana en tu ciudad? | 3 | Primera pantalla, sin bajar |
| ¿Qué día conviene tender la ropa? | 4 | Primera pantalla, sin bajar |
| ¿Hubo algún sismo fuerte hoy? | 2 | Primera pantalla, sin bajar |

Los toques son los mismos que antes del paso 3. Por eso no se tocó el menú ni se reordenó a fondo ninguna pantalla: no hay evidencia que lo pida.

## Qué sigue

No quedan hallazgos abiertos.

- **Comprobado en producción** el 31/12/2026, a 390 px: Inicio, Secado de ropa, Terremotos, Volcanes, Avisos y Lavar el auto cargan sin errores y sin textos de menos de 12 px.
- **Queda a mano:** apagar GitHub Pages, donde sigue la última copia del mapa de presión.
- **Prueba con personas:** si algún día hay gente disponible, [`GUION-PRUEBA-5-PERSONAS.md`](GUION-PRUEBA-5-PERSONAS.md) sirve tal como está. Con 2 personas ya se aprende algo.

## Cómo se midió

- **Herramientas:** los scripts de la skill `ux-ui-audit` corridos con Chromium, lectura completa de los textos, comparación con las respuestas de la API y capturas en ambos tamaños.
- **Descartado:** el script marcó sin nombre el botón de Cafecito, pero su imagen tiene `alt`. Es un falso positivo.
- **Diferencia de hora:** U01 combina dos cargas separadas por unos 10 minutos; el orden de los sismos fue el mismo.

**No se pudo verificar:**

- iPhone, Safari, Firefox, lectores de pantalla y toques reales.
- Pantallas de día, con tormenta, con avisos del SMN o con un volcán en alerta. La auditoría fue una noche despejada.
- Respuestas del asistente Mora y notificaciones reales: no se gastó cuota ni se creó ninguna suscripción.
- Opinión de usuarios. No hay datos de uso y la prueba con 5 personas se canceló.
