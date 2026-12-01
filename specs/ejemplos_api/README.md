# Ejemplos de la API (Salaverry)

Un archivo por respuesta del contrato de `specs/design.md` §8, con las cifras
reales de Oechsle Salaverry (abril a septiembre de 2026, tipo de cambio
S/ 3,45). Sirven para los mocks del frontend (`src/api/mocks/`,
`VITE_USE_MOCK=true`).

La prueba `backend/tests/test_ejemplos_api.py` comprueba que cada archivo cumple
el formato de §8 (modelos de `backend/app/schemas/`) y que las cifras coinciden
con lo que calcula el backend. Si un detector cambia, esa prueba falla y hay que
regenerar el ejemplo.

## Archivos

| Archivo | Endpoint |
| --- | --- |
| `health.json` | `GET /health` |
| `sedes.json` | `GET /sedes` |
| `sedes_crear.json` | `POST /sedes` (respuesta `202`) |
| `sede.json` | `GET /sedes/{id}` |
| `plata.json` | `GET /sedes/{id}/plata` |
| `fallas.json` | `GET /sedes/{id}/fallas` |
| `acciones.json` | `GET /sedes/{id}/acciones` |
| `evidencia_serie.json` | `GET /sedes/{id}/evidencia/6` (noches, tipo `serie`) |
| `evidencia_barras.json` | `GET /sedes/{id}/evidencia/8` (cobro de la red, tipo `barras`) |
| `evidencia_recibo.json` | `GET /sedes/{id}/evidencia/{hallazgo_id}`, tipo `recibo` (ejemplo de formato) |
| `evidencia_plano.json` | `GET /sedes/{id}/evidencia/{hallazgo_id}`, tipo `plano` (ejemplo de formato) |
| `plano.json` | `GET /sedes/{id}/plano` |
| `chat_pedido.json` | `POST /sedes/{id}/chat` (cuerpo del pedido) |
| `chat_respuesta.json` | `POST /sedes/{id}/chat` (respuesta) |
| `error.json` | Cualquier error (por ejemplo `404`) |

Ids: los hallazgos van del 1 al 9 en el orden del registro de detectores
(`detectors/__init__.py`): 1 `reparto_por_area`, 2 `precio_energia`,
3 `causa_horario_caro`, 4 `factor_potencia`, 5 `equipo_apagado`,
6 `noches_anomalas`, 7 `limite_contrato`, 8 `cobro_vad`,
9 `banco_condensadores`. Las acciones, del 1 al 6 en el orden en que se crean
(hallazgos 2, 5, 6, 7, 8 y 9).

El hallazgo 9 (equipo que evita la multa, `banco_condensadores`, B10b) usa el
plano: hoy `data/procesado/salaverry/plano.json` es el provisional de B8a
(lectura manual). `/evidencia/9` es de tipo `serie` (por hora del horario de
tienda: lo que piden los equipos, lo que compensa y el tamaño según el plano);
no tiene archivo de ejemplo propio: el formato es el de `evidencia_serie.json`.

## De dónde sale cada número

Todo sale de `data/procesado/salaverry/` (consumo, medidores, energía del mes y
`recibos.json`) pasado por el código del backend. Montos en soles enteros con
`round_soles` (redondeo al entero más cercano, ,5 sube).

| Dónde | Número | Lo calcula |
| --- | --- | --- |
| `plata.por_mes` | electricidad, demanda, multas, otros, total | `billing.cost_by_type(...).rounded()` por recibo (D§5) |
| `plata.total_periodo` | 862 792 | suma de `billing.total_in_soles` de los 6 recibos, redondeada |
| `plata.promedio_mensual`, `sedes.gasto_mensual_promedio` | 143 799 | ese total ÷ 6, redondeado |
| `plata.por_area` | `soles_mes`, `porcentaje` | detector `reparto_por_area` (`datos.por_area`), redondeados |
| `plata.por_area` | `area`, `tablero` | `services/areas.py` con `data/procesado/salaverry/areas.json` |
| `soles_mes` de cada hallazgo | 67 108 · 23 955 · 2 415 · 1 315 · 1 286 | `soles_mes` del detector, redondeado; `null` si el detector no le pone monto. 1 286 = multa por reactiva promedio de los 6 recibos con IGV (`banco_condensadores`) |
| `nota_certeza` | texto | el detector (Python); `null` si no tiene. En el hallazgo 9 incluye las cifras distintas del plano (220,8 / 216 / 129) y la que se usa (la menor) |
| `acciones.ahorro_soles_anio` | 28 985 · 15 435 | `accion.ahorro_soles_anio` de `noches_anomalas` y `banco_condensadores` (1 286,27 × 12 = 15 435,25); `null` en las demás |
| `acciones.urgencia`, `quien` | — | el detector |
| `sedes.recuperable_anio` | 44 420 | suma de `ahorro_soles_anio` (los `null` no suman): 28 985 + 15 435 |
| `sedes.fallas` | 5 | hallazgos de la pantalla "fallas" |
| `sede.periodo`, `sede.tipo_cambio` | 2026-04 a 2026-09; 3,45 | meses de los recibos; `TIPO_CAMBIO` |
| `evidencia_serie.json`, `evidencia_barras.json` | puntos | `evidencia` guardada por `noches_anomalas` y `cobro_vad`; `y` redondeado a 2 decimales |
| `evidencia_recibo.json` | 11 642,77 y 11 848,90 | cargos "VAD - Horas Punta" de abril y mayo de `recibos.json` con `billing.charge_in_soles` (con IGV), 2 decimales |
| `evidencia_plano.json` | `valor_diseno` | `backend/tests/fixtures/plano_referencia.md` (lectura manual del plano, F3) |
| `evidencia_plano.json` | `valor_medido` | máximo de 15 minutos en `consumo_15min`, redondeado a 1 decimal (half-up): 393,887 → 393,9; 191,491 → 191,5; 193,874 → 193,9 |
| `plano.json` | potencias y capacidades | `plano_referencia.md`; bancos con la suma de sus escalones (regla de D§6); "a confirmar" donde el plano trae dos cifras |
| `chat_respuesta.json` | 114, 39 y 127,52 | precios de los recibos (CA4.2): promedio jul–set 114,01 y abr–jun 38,98 USD/MWh |

**Ahorro anual.** Es el monto mensual **sin redondear** × 12, y recién después
se redondea. Por eso `noches_anomalas` muestra 2 415 al mes y 28 985 al año: el
detector calcula 2 415,414233… × 12 = 28 984,9708 → 28 985, aunque
2 415 × 12 = 28 980. El cálculo es así a propósito y no se cambia.

**`reparto_por_area` no va en `plata.hallazgos`**: sus cifras ya son `por_area`
y `por_mes`. Su id (1) existe igual en la base.

## Texto de ejemplo (lo escribirá la IA)

Estos campos traen **texto de ejemplo**: en la app real los escribe un agente de
IA y pueden cambiar de redacción (nunca de cifras):

- `titulo` y `explicacion` de cada hallazgo (`plata.json`, `fallas.json`):
  el asesor (B14). **Hasta B14 la API real los devuelve `null`.**
- `que_hacer` de cada acción (`acciones.json`): el asesor lo pasa a lenguaje
  simple a partir del texto del detector. También el `costo` "Sin costo
  (reclamo)" de la acción 5; los `costo` en `null` se muestran como
  "Por cotizar".
- `area` en `plata.por_area` ("Aire acondicionado", "Tienda", "Emergencia"):
  hoy vienen de `areas.json`, escrito a mano desde el plano; luego lo escribe el
  lector de plano (B8). "Sin medir" es fijo.
- En `plano.json`: `nombre` de cada elemento y los códigos de los bancos
  (`BC-TG-TR1`, `BC-TG-TR2`, que el plano no trae): el lector de plano (B8).
- `respuesta` y `fuentes` del chat (`chat_respuesta.json`) y el historial de
  `chat_pedido.json`: el chat (B16).
- `titulo` de `evidencia_recibo.json` y `evidencia_plano.json`, y el `elemento`
  "Aire acondicionado (TG-TR2)": ejemplos de formato; hoy ningún detector emite
  esos dos tipos (`plano` lo emitirá `plano_vs_real`, B11).
- `nombre` de la sede, `sedes_crear.json` (id 2) y el mensaje de `error.json`:
  ilustrativos.
