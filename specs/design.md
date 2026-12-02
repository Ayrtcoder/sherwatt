# Diseño — Sherwatt

Cómo se construye lo que pide `requirements.md`. Si una tarea obliga a cambiar
este archivo, se cambia primero aquí y después el código.

## 1. Arquitectura

```
Navegador (React)
   │  HTTP JSON  /api/v1/...
   ▼
FastAPI (backend/app/api)          ← rutas delgadas, sin lógica
   │
   ▼
Servicios (backend/app/services)
   ├─ ingestion/   CSV de Zeia → consumo cada 15 min (Python)
   ├─ agents/      lector de plano, lector de recibos, asesor, revisor, chat (IA)
   ├─ billing/     valor de cada kW, tipo de cambio, IGV (Python)
   ├─ detectors/   un detector por archivo, todos con la misma interfaz (Python)
   └─ pipeline.py  orquesta el procesamiento de una sede
   │
   ▼
Base de datos (SQLModel)  ← SQLite en el prototipo; PostgreSQL en producción
data/procesado/<sede>/    ← resultados de los lectores de IA (caché, va al repo)
```

Principio central: **la IA lee y explica; Python calcula.**

## 2. Procesamiento de una sede (pipeline)

Se dispara al crear una sede (`POST /sedes`) y corre en segundo plano
(`BackgroundTasks` de FastAPI en el prototipo). Cada etapa actualiza
`sedes.estado` y `sedes.etapa` para que el frontend muestre el avance.

1. **Consumo** (`ingestion/`): descomprimir si es ZIP → leer CSV por partes →
   limpiar (sección 4) → guardar en `consumo_15min`.
2. **Plano** (`agents/plan_reader.py`): PDF → cada página es una lámina, en
   imagen de 200 ppp (escala de grises) → dos llamadas a la IA → `PlanReadout`
   (JSON validado con Pydantic) → Python valida, calcula y une con los medidores
   (§2.1) → guardar en `data/procesado/<sede>/plano.json` y en `equipos`. En
   Salaverry, la salida se compara contra
   `backend/tests/fixtures/plano_referencia.json` (lectura manual del plano, F3).
   - **Paso 1, clasificar las láminas** (1 llamada): la vista general de cada
     lámina (lado largo de 1 568 px) y su texto del PDF. La IA devuelve, por
     lámina, código, título, si es el diagrama unifilar general y si el plano
     dice que es de otra obra. Solo se leen las láminas de unifilar general que
     no son de otra obra; si no hay ninguna, error en español.
   - **Paso 2, leer el diagrama** (1 llamada con esas láminas): por cada una,
     su vista general y **recortes de 1 280 × 1 280 px con 15 % de solape**
     (paso de 1 088 px; el último recorte de cada fila y columna se alinea con el
     borde). Así un texto de 10 px se lee sin que el proveedor reduzca la imagen
     (Claude: ≤ 2 576 px y ≤ 3,75 MP; Gemini: resolución `ultra_high`, §7). Los
     recortes casi en blanco (menos de 0,2 % de píxeles oscuros) no se envían.
     El texto indica el orden de las imágenes y la posición de cada recorte, y
     trae el texto del PDF que cae en cada recorte (exacto, pero incompleto: las
     tablas suelen estar dibujadas).
   - **Validación y reintento:** en cada paso, si el JSON no cumple el esquema o
     la lectura no pasa `validate_readout` (§2.1; en el paso 1, cada lámina
     aparece una vez), un reintento que le dice a la IA qué no cuadró, igual que
     el lector de recibos (§5). Si vuelve a fallar, error en español.
3. **Recibos** (`agents/bill_reader.py`): PDF → texto de cada página y su
   imagen (150 ppp; el texto solo mezcla columnas, la imagen muestra qué número
   va con cada etiqueta) → el agente devuelve los cargos (JSON validado) →
   `billing/` valida que sumen el total → guardar en `recibos` y
   `cargos_recibo`, y en `data/procesado/<sede>/recibos.json`.
4. **Análisis** (`detectors/`): correr todos los detectores registrados →
   guardar `hallazgos` y `acciones`.
5. **Textos** (`agents/advisor.py` + `agents/clarity_reviewer.py`): el asesor
   redacta títulos y explicaciones a partir de los hallazgos (sin cambiar
   números); el revisor los valida (máximo 2 vueltas) → guardar.
6. `sedes.estado = "lista"`.

Si una etapa falla, `sedes.estado = "error"` y `sedes.error` guarda un mensaje
en lenguaje simple. Si existe caché en `data/procesado/<sede>/`, las etapas 2 y
3 la usan y no llaman a la IA.

**Agregar sede (B15, `services/site_upload.py` y `services/pipeline.py`).**

- **Recepción.** `POST /sedes` revisa al instante el nombre, que venga cada
  archivo, su extensión y su firma (`%PDF`, ZIP, PNG, JPEG); si algo falla,
  responde `400` sin crear la sede. Si todo está bien, crea la sede
  (`procesando`, `consumo`) con `carpeta = subidas/<id>-<8 hex al azar>`, copia
  los originales por partes a `DATA_DIR/crudo/subidas/<id>-<hex>/{consumo,plano,recibos}/`
  (no van al repositorio) calculando su SHA-256, responde `202` y encola
  `run_pipeline` con `BackgroundTasks`.
- **Etapas.** Cada una escribe sus archivos en `DATA_DIR/procesado/subidas/<id>-<hex>/`
  con el mismo formato de la tabla de abajo (la carpeta no va al repositorio y no
  tiene `sede.json`, así que `cargar_demo` no la carga): consumo (`ingest` →
  4 archivos), plano (lector → `plano.json` y `areas.json`; acepta PDF y también
  PNG/JPG, cada imagen es una lámina sin texto del PDF), recibos (lector, uno
  por PDF → `recibos.json`), análisis (detectores en memoria), textos (asesor →
  `textos.json`). Al final, **en una sola transacción**, se carga todo a la base
  con el mismo código que `cargar_demo` y la sede pasa a `lista`.
- **Errores.** El mensaje empieza con la etapa ("Consumo: …", "Plano: …",
  "Recibos: …") y nombra el archivo cuando se sabe; `etapa` queda en la que falló.
  Un error inesperado guarda "Ocurrió un error inesperado en la etapa <etapa>.
  Intenta de nuevo." y la traza solo va al log. **Textos:** si el asesor no
  aprueba o la IA falla, la sede queda `lista` sin textos (título y explicación
  null, acción del detector), como `cargar_demo` sin `textos.json`.
- **Reinicio.** Al arrancar la API, toda sede en `procesando` pasa a `error` con
  "El procesamiento se interrumpió. Vuelve a subir los archivos." No se reanuda.
- **Caché por huella (`services/fingerprints.py`).** Cada carpeta puede tener
  `huellas.json`: `consumo` (SHA-256 del CSV; si llegó en ZIP, del CSV de
  adentro, igual que `ingesta.json`), `plano` (lista ordenada de las huellas de
  sus archivos) y `recibos` ({huella: mes}). Antes de cada etapa se buscan
  huellas iguales en las carpetas de `DATA_DIR/procesado/` y `procesado/subidas/`:
  consumo igual → se copian sus 4 archivos; plano igual (mismo conjunto) → se
  copian `plano.json` y `areas.json` si el consumo vino de la misma carpeta, y si
  no, se rearma con `build_plan` desde su `lectura` y los medidores nuevos; cada
  recibo conocido → su `BillData`, y solo los nuevos van a la IA; textos → un
  `textos.json` de otra carpeta que pase `read_candidate` con los hallazgos
  nuevos. Así, volver a subir los archivos de una sede ya procesada no llama a la
  IA. `python -m scripts.registrar_huellas --sede <carpeta>` escribe el
  `huellas.json` de una sede de demo desde sus archivos de `DATA_DIR/crudo/`
  (el mes de cada recibo sale de `crudo/lector_recibos/<sede>/llamadas.json`).
- **Modelos por etapa.** Plano: `PLANO_LLM_PROVIDER`/`PLANO_LLM_MODEL` (por
  defecto `claude`, `claude-sonnet-5-5`). Recibos: `LLM_PROVIDER`/`LLM_MODEL`.
  Textos: `TEXTOS_LLM_PROVIDER`/`TEXTOS_LLM_MODEL` (por defecto `claude`).
  Sin caché, una sede como Salaverry cuesta unos USD 0,61 (plano 0,33, recibos
  0,064 con `gemini-3.5-flash-lite`, textos 0,22).

**Consumo procesado** (`data/procesado/<sede>/`, va al repositorio; lo escribe
`python -m scripts.procesar_consumo` y lo lee `cargar_demo`). Los medidores se
nombran por `nombre`, no por id (los id los pone la base al cargar). Cifras con
3 decimales; una celda vacía es null.

| Archivo | Contenido |
| --- | --- |
| `consumo_15min.csv.gz` | `medidor`, `ts` (AAAA-MM-DD HH:MM, inicio del intervalo, hora de Lima), `kw`, `kvar`, `muestras` |
| `medidores.json` | Lista con `nombre`, `tablero`, `unidad_original`, `duplicado_de`, `es_general`, `padre`, `grupo_completo` |
| `energia_mensual.csv` | `medidor`, `mes`, `kwh`, `kvarh` |
| `ingesta.json` | Resumen: `archivo` y `sha256` del CSV de origen, `filas_leidas`, `filas_repetidas_eliminadas`, `pares_duplicados` (`duplicado`, `original`, `correlacion`, `diferencia_media`) |
| `recibos.json` | Lista de recibos en el formato `BillData` (`billing/models.py`): datos del recibo, `cargos` (con `moneda` y `lleva_igv`) y totales. Lo escribe el lector de recibos (B7). **Salaverry:** escrito por el lector (B7) el 2026-11-30 y verificado contra `backend/tests/fixtures/recibos_referencia.json` (lectura manual): monto, categoría y `lleva_igv` de cada cargo, totales, subtotales y fechas exactos; el concepto es el texto original del recibo. `python -m scripts.leer_recibos` guarda primero un candidato en `data/crudo/lector_recibos/<sede>/` (no va al repositorio; incluye `llamadas.json` con tokens y costo) y solo con `--reemplazar` lo copia aquí |
| `sede.json` | Datos de la sede que no salen de los archivos: `nombre` (el que ve el gerente). `cargar_demo` carga cada carpeta de `data/procesado/` que lo tenga |
| `huellas.json` | Huellas SHA-256 de los archivos de origen (consumo, plano y recibos con su mes), para la caché de B15 (ver "Agregar sede") |
| `plano.json` | Formato `PlanData` (`services/plan/models.py`): `lectura` (lo que leyó la IA, formato `PlanReadout`: láminas con su código, título, si son el unifilar general y si son de otra obra; elementos con `codigo`, `nombre_plano`, `nombre`, `area`, `alias`, `tipo`, `padre`, `otros_padres`, **todas** sus `cifras` y `lamina`) y `elementos` (lo que calcula Python a partir de la lectura, §2.1). Lo escribe `python -m scripts.leer_plano`, que guarda primero un candidato en `data/crudo/lector_plano/<sede>/<origen>/` (`<origen>` = `referencia` o el modelo de IA; con la IA incluye `llamadas.json` con tokens, costo y qué no cuadró, y si la lectura falla, `lectura_fallida.json` con las láminas del paso 1 y la última respuesta; no va al repositorio) y solo con `--reemplazar` lo copia aquí. `--solo-recortes` guarda las imágenes que se enviarían en `data/crudo/lector_plano/<sede>/recortes/` (nunca van al repositorio) y estima tokens y costo por modelo, sin llamar a la IA. La comparación con la referencia es campo por campo y sin tolerancia; no bloquean: `nombre`, `area` y título y código de lámina (textos), un código o padre que solo cambia en mayúsculas, tildes, espacios o signos, o que es el otro código impreso del mismo elemento (el código de uno es alias del otro, en los dos sentidos), ni `otra_obra` de una lámina que no es de unifilar general (no se lee en detalle ni se usa). La `lamina` de cada elemento se compara por el archivo de esa lámina. Si no existe, la sede no tiene `equipos`. **Provisional en Salaverry:** escrito el 2026-11-30 con `--desde-referencia --reemplazar` desde `backend/tests/fixtures/plano_referencia.json` (lectura manual de IE-02, F3, revisada contra la lámina); la salida del lector con IA (B8b) se compara contra él y solo lo reemplaza si cumple su criterio |
| `areas.json` | Lista con `medidor` (medidor general), `tablero` (código del tablero en el plano) y `area` (nombre para mostrar); ver §8 "Nombres de áreas". Lo lee solo `services/areas.py`. `leer_plano` lo genera junto con el candidato: una fila por medidor general unido a un elemento que tiene `area`. Solo se reemplaza con `--reemplazar-areas` (cambia nombres que ve el gerente). **Provisional en Salaverry:** escrito a mano desde `plano_referencia.md` |

### 2.1 Del plano leído a los equipos (Python, `services/plan/`)

La IA solo copia lo que ve (`PlanReadout`). **No elige ni suma:** si el plano da
dos cifras para lo mismo, devuelve las dos. Cada cifra tiene `magnitud`
(`capacidad_kva`, `capacidad_kvar`, `escalon_kvar`, `carga_instalada_kw`,
`maxima_demanda_kw`, `potencia_kw`), `valor`, `cantidad` (solo en escalones:
"5 × 25,8") y `donde` (texto libre, por ejemplo "título del banco"). Tensiones,
corrientes y fusibles no se leen (no los usa ningún cálculo).

**Nombres repetidos sin código** (`name_unnamed_duplicates`, la aplica el lector
antes de validar): si dos o más elementos **sin código** tienen el mismo
`nombre_plano` (sin mayúsculas, tildes ni signos) y **padres distintos**, cada uno
pasa a llamarse "<nombre_plano> de <padre>" y se quitan los alias iguales al
nombre anterior (por ejemplo, dos bancos "Banco de condensadores" de tableros
distintos). Si alguno tiene código, o comparten padre, no se cambia nada y la
validación falla como siempre.

**Alias repetidos** (`drop_shared_aliases`, la aplica el lector antes de
validar): un alias que aparece en dos o más elementos (como alias, código o
`nombre_plano` de otro, comparado sin mayúsculas, tildes ni signos) se descarta
de todas las listas de alias: una etiqueta repetida no identifica a nadie (por
ejemplo, un número de circuito "C1" escrito en dos tableros). Los códigos y
`nombre_plano` no se tocan: si se repiten, la validación falla como siempre.

**Escalones iguales** (`merge_equal_steps`, la aplican el lector y `build_plan`):
en cada banco, las cifras `escalon_kvar` del mismo valor se juntan en una sola,
sumando su `cantidad` (1 × 25,8 fijo + 4 × 25,8 automáticos → 5 × 25,8; `donde`
une los lugares sin repetir). Escalones de distinto valor no se juntan. La
capacidad del banco no cambia; así la lectura queda igual sin importar cómo la IA
agrupó los escalones.

**Validación de la lectura** (`validate_readout`; si falla, es un error en
español): identificadores únicos (un identificador es el `codigo`, el
`nombre_plano` o un alias, comparados sin mayúsculas, tildes ni signos), cada
`padre` y `otros_padres` apunta a exactamente un elemento, el árbol no tiene
ciclos, los valores son > 0, `cantidad` es un entero ≥ 1 y solo va en
`escalon_kvar`, cada magnitud va en su tipo (`capacidad_kva`: transformador o
tablero —el kVA de su transformador de alimentación—; `capacidad_kvar` y
`escalon_kvar`: banco de condensadores) y las láminas citadas existen (por su
código, o por su archivo si no tiene).

**Cálculos** (cifras a 2 decimales):

- **Código** (`id` de `/plano`): el `codigo` impreso; si no hay, `BC-<código del
  padre>` en un banco de condensadores y el `nombre_plano` en los demás.
- **Potencia de alimentador** de un elemento: su cifra `potencia_kw`; si no tiene
  y tampoco tiene carga instalada ni máxima demanda, la suma de la potencia de
  alimentador de sus hijos (los que la tengan); si no, ninguna.
- `potencia_diseno_kw`: máxima demanda; si no hay, carga instalada; si no hay,
  la potencia de alimentador. En transformadores y bancos, null.
- `capacidad_kva` (solo transformadores): la menor de sus cifras.
- `capacidad_kvar` (bancos, regla de §6): la suma de los escalones (cantidad ×
  valor) y las cifras `capacidad_kvar`; se usa la menor.
- **Certeza** `a_confirmar` (con su `motivo`) si: una magnitud tiene cifras
  distintas (la suma de escalones cuenta como cifra de `capacidad_kvar`), la
  carga instalada no es igual a la suma de la potencia de alimentador de sus
  hijos, o la IA marcó el elemento como no legible. Si no, `confirmado`.

**Unión con los medidores** (R3, CA3.2): se normalizan los textos (mayúsculas,
sin tildes; las palabras son las secuencias de letras y números). Un medidor
coincide con un elemento si uno de sus identificadores, sin espacios, es igual a
varias palabras seguidas del nombre del medidor, juntas ("TF-UMAS 1" ↔
"TF-UMAS1"). Para cada medidor gana el elemento con la coincidencia más larga; si
hay empate entre dos elementos, no se une. Si a un elemento le tocan varios
medidores, se usa el que no es duplicado (§4); si siguen siendo varios, ninguno.
Los medidores y elementos sin unir se listan en el informe de `leer_plano`.

**A la base** (`equipos`, al cargar la sede): un elemento por fila, salvo las
celdas de media tensión (el árbol empieza en los transformadores; un padre que es
celda queda null). El grupo electrógeno va como `equipo`. `padre_id` es el
`padre` (los `otros_padres` solo quedan en `plano.json`). `fuente` = código de la
lámina.

**Producción:** las etapas pasan a una cola de trabajos (por ejemplo RQ o
Celery) y los archivos a un almacenamiento de objetos. La interfaz de
`pipeline.py` no cambia.

## 3. Modelo de datos

Nombres de tablas y columnas en español (son conceptos del negocio); el código
Python que las usa, en inglés. Todas las tablas tienen `id` y `creado_en`.

| Tabla | Columnas principales |
| --- | --- |
| `sedes` | `nombre`, `estado` (procesando/lista/error), `etapa`, `error`, `potencia_contratada_kw`, `moneda_base` ("PEN"), `carpeta` (nombre de su carpeta en `data/procesado/`, o null) |
| `medidores` | `sede_id`, `nombre` (como en el CSV), `tablero` (columna Tablero del CSV), `unidad_original` (MW/kW), `duplicado_de` (id o null), `es_general` (bool), `padre_id` (el medidor general de su grupo; null si es general o duplicado), `grupo_completo` (bool; solo tiene sentido en el general) |
| `equipos` | `sede_id`, `codigo` (como aparece en el plano, por ejemplo un código de tablero; es el `id` de `/plano`), `nombre` (para mostrar), `tipo` (transformador/tablero/equipo/banco_condensadores), `padre_id`, `potencia_diseno_kw`, `capacidad_kva` (transformadores), `capacidad_kvar` (bancos de condensadores), `medidor_id` (o null), `certeza` (confirmado/a_confirmar), `fuente` (hoja del plano). Se llena desde `plano.json` con las reglas de §2.1; todas las cifras del plano quedan solo en `plano.json` |
| `consumo_15min` | `sede_id`, `medidor_id`, `ts` (inicio del intervalo, hora de Lima), `kw`, `kvar`, `muestras` (minutos con dato) |
| `energia_mensual` | `sede_id`, `medidor_id`, `mes` (AAAA-MM), `kwh`, `kvarh` (calculados de los contadores acumulados, sección 4) |
| `recibos` | `sede_id`, `mes` (AAAA-MM), `proveedor`, `energia_mwh`, `precio_energia_usd_mwh`, `demanda_coincidente_kw`, `demanda_coincidente_ts` (fecha y hora que indica el recibo; es el fin del intervalo de 15 minutos), `demanda_max_punta_kw`, `demanda_max_fuera_punta_kw`, `potencia_contratada_punta_kw`, `potencia_contratada_fuera_punta_kw`, `total_usd` y `total_pen` ("Total a pagar", con IGV), `valido` (bool) |
| `cargos_recibo` | `recibo_id`, `concepto` (texto original), `categoria` (energia/demanda/reactiva/otros), `cantidad`, `unidad`, `precio_unitario`, `monto` (sin IGV), `moneda` (USD/PEN), `lleva_igv` (bool: si al monto se le suma IGV; por ejemplo LER y FISE no lo llevan) |
| `hallazgos` | `sede_id`, `detector`, `pantalla` (plata/fallas/acciones/tecnico; `tecnico` no sale en ninguna pantalla de la API, solo en `/evidencia/{id}`), `titulo`, `explicacion`, `soles_mes` (vacío si el hallazgo no tiene monto propio), `certeza` (confirmado/probable), `nota_certeza` (qué falta confirmar, si aplica), `evidencia` (JSON), `datos` (JSON con las cifras calculadas) |
| `acciones` | `sede_id`, `hallazgo_id`, `que_hacer`, `quien`, `costo` (texto o "por cotizar"), `ahorro_soles_anio`, `urgencia` (ya/este_mes/planificar; obligatoria, la decide el detector en Python) |

Índice obligatorio (único): `consumo_15min (sede_id, medidor_id, ts)`.

Restricciones únicas:

- `recibos (sede_id, mes)`: un recibo por mes en cada sede.
- `medidores (sede_id, nombre)`: un medidor con el mismo nombre por sede.
- `energia_mensual (sede_id, medidor_id, mes)`: un valor por medidor y mes.

Fechas y horas:

- `consumo_15min.ts` se guarda sin zona horaria y siempre en hora de Lima. Perú
  no cambia de hora en el año, así que no hay ambigüedad.
- `creado_en` se guarda en UTC.

**`sedes.carpeta` (seguridad).** La genera siempre el backend (`cargar_demo`
usa el nombre de una carpeta que ya existe; `POST /sedes`, B15, la generará él
mismo) y **nunca** se toma de un texto del usuario. Toda ruta de una sede se
arma con `services/site_folder.py` (`site_folder`), que resuelve
`DATA_DIR/procesado/<carpeta>` y falla con un error claro si la ruta queda
fuera de `DATA_DIR/procesado/` (por ejemplo con `../`, una ruta absoluta o un
nombre vacío).

Quién llena cada campo de `acciones`:

- `urgencia` la decide el detector en Python y es obligatoria: el orden de las
  acciones (CA8.1) no depende de la IA.
- El detector propone `que_hacer`, `quien` y `costo`. El asesor redacta la
  indicación y conserva el responsable y la estimación del detector. Sin
  estimación, el costo queda nulo.

El motor se configura solo con `DATABASE_URL`. Nada de SQL específico de SQLite.
En SQLite se activan el modo WAL y las claves foráneas al conectar.

## 4. Limpieza del consumo (formato de exportación de Zeia)

Columnas usadas del CSV: `Fecha`, `Hora`, `Tablero`, `Punto de Medicion`,
`Potencia activa total`, `Potencia reactiva total`,
`Consumo de energía activa hacia adelante`,
`Consumo de energía reactiva hacia adelante`.

1. Leer por partes (`chunksize`) solo esas columnas; `Tablero` y `Punto de
   Medicion` como categorías.
2. `ts = Fecha + Hora`. Eliminar filas duplicadas por (`Punto de Medicion`, `ts`).
3. **Unidades:** por medidor, si el máximo de la potencia activa es < 5, la
   unidad es MW → potencia ×1000 a kW. La potencia reactiva de esos medidores
   ya viene en kVAr; la de los medidores en kW viene en VAr → ÷1000.
   (Regla verificada con Salaverry; registrar en `medidores.unidad_original`.)
4. **Medidores duplicados:** para cada par de medidores de distinto `Tablero`,
   si la correlación de la potencia cada 15 minutos es ≥ 0,99 y la diferencia
   media es < 10 % del promedio, el de menor promedio se marca `duplicado_de`
   el otro. Ambas se calculan solo en los intervalos con dato de los dos
   medidores; diferencia media = promedio de |a − b| ÷ promedio del medidor
   mayor. (Salaverry: "Red normal" es duplicado de "Llave General TGE-TR1".)
5. **Jerarquía:** en cada grupo de `Tablero`, sin contar los medidores marcados
   como duplicados en el paso 4, el medidor de mayor consumo promedio es el general y los demás son sus hijos. Si los hijos suman casi lo
   mismo que el general (diferencia < 5 %), el grupo es "completo" (sirve para
   el detector del banco de condensadores). Si suman más del 105 %, el detector
   `calidad_datos` lo reporta (sus notas no se guardan: las recalcula a partir
   de esta jerarquía). Se guarda en `medidores`: `es_general`, `padre_id` y
   `grupo_completo`. (Salaverry: TG-TR2 es completo con sus 8 hijos; los 4
   tableros de alumbrado suman 8 % más que TG-TR1 en promedio, entre 2 % y 13 %
   según el mes; "Red de emergencia" marca casi 0 kW.)
   Totales de la sede = suma de los generales no duplicados.
6. Promediar a 15 minutos (`muestras` = minutos con dato). No rellenar vacíos.
7. **Energía del mes (contadores acumulados):** las columnas `Consumo de energía
   activa hacia adelante` y `Consumo de energía reactiva hacia adelante` vienen
   en kWh y kVArh. El contador de reactiva solo cuenta la reactiva inductiva
   (Q > 0), que es la que cobra el recibo. Un 0 es dato faltante. Por medidor,
   en orden de `ts`, la energía del mes es la suma de las diferencias positivas
   entre lecturas válidas consecutivas; una diferencia negativa (reinicio del
   contador) se ignora. Cada diferencia cuenta en el mes de la lectura
   posterior. Se guarda en `energia_mensual`.

   **Validación del contador**, por medidor y mes, contra los intervalos de
   15 minutos (integral = Σ valor × 0,25 h, solo intervalos con dato):
   - Reactiva: si la integral de max(Q, 0) es menor que 1 % de la integral de
     |Q|, el contador vale aunque dé casi 0 (casi no hubo reactiva inductiva).
     Si no, y el contador da menos de la mitad de la integral de max(Q, 0),
     `kvarh = null` (contador no confiable; lo reporta `calidad_datos`).
   - Activa: el mismo criterio con P en lugar de Q (`kwh = null` si no es
     confiable).
   (Salaverry: `kvarh = null` solo en TD-A3 en abril, mayo y junio; los demás
   meses y medidores son válidos, y la activa es válida en todos. Los
   contadores válidos coinciden con la integral entre 99,9 % y 106 %.)

**Horarios de la sede** (se calculan de los datos, nunca se fijan en el código):

- Perfil horario = consumo total promedio por hora del día.
- **Horario de tienda:** horas con consumo ≥ 60 % del máximo del perfil.
  (Salaverry: 9:00 a 21:00.)
- **Horario cerrado:** horas con consumo < 15 % del máximo del perfil.
  (Salaverry: 23:00 a 8:00.)
- **Horario caro (hora punta):** 18:00 a 23:00. Es regla tarifaria peruana, va en
  `config.py` (`HORA_PUNTA_INICIO`, `HORA_PUNTA_FIN`).

## 5. Facturación (`billing/`)

- `TIPO_CAMBIO` (S/ por USD) desde `.env`; por defecto 3,45.
- `IGV = 0,18` en `config.py`.
- **Total del recibo en soles** = `total_usd × TIPO_CAMBIO + total_pen`, donde
  `total_usd` y `total_pen` son los "Total a pagar" del recibo (ya incluyen IGV).
- **Monto de un cargo en soles con IGV** = `monto × (TIPO_CAMBIO si es USD) ×
  (1,18 si lleva_igv)`.
- **Validación del recibo (R4):** en USD, Σ cargos con IGV = `total_usd`; en
  S/, Σ cargos con IGV = `total_pen`; tolerancia USD 1 y S/ 1. Si no cuadra,
  `valido = false` ("a revisar").
- **Revisión de la lectura (B7, tolerancia 0,01):** Σ montos en USD =
  `subtotal_usd` (si el recibo lo trae); Σ cargos en USD con IGV = `total_usd`;
  Σ cargos en S/ con IGV (según `lleva_igv`) = `total_pen`. Solo avisa (log e
  informe del lector): no cambia `valido`. `subtotal_peajes_pen` no se revisa
  con una fórmula porque `BillData` no guarda la sección de cada cargo.
- **Cantidad × precio (B7, aviso):** en cada cargo con cantidad y precio
  unitario, cantidad × precio debe dar el monto con tolerancia del 1 % del monto
  (mínimo 0,01), porque el recibo imprime cantidades y precios redondeados. Si
  la unidad de la columna del precio (`unidad_precio`, que la IA copia en
  `BillReadout` y no se guarda) contiene "ctm" (céntimos), el precio se divide
  entre 100 antes de comparar. Solo avisa; no cambia `valido`.
- **IGV de cada cargo (B7): lo decide Python.** La IA no devuelve `lleva_igv`:
  devuelve las secciones del recibo (subtotal, IGV y total impresos; IGV 0 o
  null si la sección no tiene línea de IGV) y la sección de cada cargo. Python
  fija `lleva_igv = (IGV impreso de su sección > 0)`. Si un cargo apunta a una
  sección que no existe, la lectura es un error (no se adivina).
- **Revisión por sección (B7, tolerancia 0,01):** los cargos de cada sección
  suman su subtotal impreso (si lo trae).
- **Un reintento (B7):** si la revisión por sección o la validación R4 (±1) no
  cuadran (o Claude, sin salida estructurada, devuelve un JSON inválido, §7), Python le pide a la IA **ese** recibo una vez más, diciéndole qué no
  cuadró (sección, suma y subtotal impreso, o la diferencia del total) y que
  copie los números tal como aparecen, sin ajustarlos. Si el segundo intento
  cuadra, se usa ese. Si vuelve a fallar, la lectura de ese recibo falla con un
  mensaje en español y no se guarda (en el pipeline la sede queda "a revisar").
  Esto reemplaza el "solo avisa" de la revisión por sección. Cada intento se
  registra (tokens, costo y qué no cuadró). La revisión ±0,01 de los totales y
  el aviso de cantidad × precio siguen siendo solo avisos.
- **Ajustes de Python a la lectura (B7), antes de validar y guardar:** se quitan
  los cargos con monto 0 (la IA copia todo; no cambian ninguna suma) y
  `demanda_coincidente_ts` queda sin zona horaria, con la hora que imprime el
  recibo. El formato guardado (`BillData`, `recibos.json`) no cambia: las
  secciones solo existen en la respuesta de la IA.
- **Por tipo de cobro (pantalla de plata), en soles con IGV:** electricidad
  (cargos `energia`), demanda (cargos `demanda`: Potencia HP, Peaje Principal y
  VAD), multas (cargos `reactiva`) y otros = total − las tres anteriores (así la
  suma siempre cuadra). Con céntimos, Salaverry abril: 35 604,48 / 49 460,49 /
  1 354,63 / 15 049,00 / 101 468,60.
  **En soles enteros (para la API):** se redondean al entero más cercano (,5
  sube) el total y las tres primeras partes, y otros = total redondeado − las
  tres; así la suma siempre cuadra. (Salaverry, abril: 35 604 / 49 460 / 1 355 /
  15 050 / 101 469, igual que el ejemplo de la sección 8.)
- **Valor de 1 kW de demanda en horario caro, al mes** =
  `(precio Potencia HP en USD × TIPO_CAMBIO + precio Peaje Principal en S/) × 1,18`.
  Los dos cargos se reconocen por palabras del concepto, sin mayúsculas ni
  tildes (términos de la tarifa peruana, no de una sede):
  - Potencia de punta: contiene "potencia" y ("hp" o "punta"), y no contiene
    "fuera" ni "hfp".
  - Peaje: contiene "peaje" y "principal".
  Si no se encuentra exactamente uno de cada uno (o falta su precio unitario),
  el valor queda en `None` (sin dato); no se inventa.
  (Salaverry: entre S/ 68,02 y S/ 71,29.)
- **Reparto por área (estimado):** cada tablero general paga:
  - energía, otros cargos y cargos fijos: según su parte de la energía facturada
    (energía del tablero en el mes = diferencia de su contador acumulado);
  - cargos por demanda: según su parte de la demanda en el intervalo de 15
    minutos de la demanda coincidente de cada recibo (el que empieza 15 minutos
    antes de la hora del recibo), o del pico en horario caro si el recibo no la
    trae; la diferencia con la demanda del recibo va a "sin medir";
  - multa por reactiva: el tablero con más reactiva no compensada.
  - "Sin medir" = facturado − medido.

## 6. Detectores

Interfaz común (`detectors/base.py`):

```python
class Detector(Protocol):
    id: str                 # "banco_condensadores"
    pantalla: str           # "plata" | "fallas" | "acciones" | "tecnico"
    def run(self, ctx: SedeContext) -> list[HallazgoData]: ...
```

`SedeContext` da acceso a consumo, medidores, recibos, horarios, valores de
facturación y el plano (`plan`: el `PlanData` de `plano.json`, o `None` si la
sede no tiene plano; los detectores que lo necesitan no se evalúan sin él) y el
resumen de la ingesta (`ingestion_summary`: el contenido de `ingesta.json`, o
`None`). La capacidad de un banco y sus cifras salen de `bank_capacity`
(`services/plan/`, §2.1); qué bancos se evalúan lo decide `evaluate_banks`
(`detectors/banco_condensadores.py`), que usan `banco_condensadores` y
`calidad_datos`. `HallazgoData` trae `soles_mes`, `certeza`, `evidencia`
y `datos` (cifras), pero **no** textos finales: esos los redacta el asesor.
Si el hallazgo lleva acción, el detector también decide su `urgencia`; la regla
de urgencia de cada detector se anota en su fila de la tabla al implementarlo.
Los detectores se registran en `detectors/__init__.py` (lista `REGISTRY`).
Agregar uno nuevo = un archivo + una línea en el registro.

| id | Pantalla | Regla | Salaverry (prueba) |
| --- | --- | --- | --- |
| `reparto_por_area` | plata | Sección 5, por mes; el área es el nombre del medidor general (el nombre amigable lo pone después el plano o el asesor). Multa: todos los cargos `reactiva` con IGV al general con más `kvarh` del mes. Porcentaje de los 6 meses = Σ soles del área ÷ Σ total. No se listan generales con menos de S/ 1 al mes. Un hallazgo; `soles_mes` = gasto mensual promedio; certeza: probable (estimado); por área y mes en `datos` | CA6.1 (TG-TR2 S/ 62 740 43,63 % · TG-TR1 S/ 39 330 27,35 % · sin medir S/ 23 665 16,46 % · TGE-TR1 S/ 18 064 12,56 %) |
| `precio_energia` | plata | Precio por MWh de cada mes; hallazgo si sube > 50 % frente al promedio de los 3 primeros meses. Monto = (precio del mes − ese promedio) × MWh del mes × tipo de cambio × 1,18. Con menos de 4 recibos no se evalúa. Un hallazgo; `soles_mes` = promedio de los meses afectados; certeza: confirmado. **Acción:** "Revisa con tu proveedor el precio de la energía de tu contrato"; quién: Gerencia / compras; costo: "Bajo (negociación)"; ahorro desconocido (vacío). **Urgencia:** `este_mes` | CA4.2, CA4.3 (jul 60 317 · ago 64 026 · set 76 981; promedio 67 108) |
| `causa_horario_caro` | plata | Parte de cada tablero general en la demanda coincidente = kW del general en el intervalo que empieza 15 minutos antes de `demanda_coincidente_ts` ÷ `demanda_coincidente_kw` del recibo. Un hallazgo; `soles_mes` = promedio mensual de los cargos `demanda` × la parte del general con mayor parte; certeza: confirmado | TG-TR2: abr 46,7 · may 48,5 · jun 45,1 · jul 52,0 · ago 46,8 · set 44,3 % |
| `factor_potencia` | plata | Factor de potencia por medidor en horario de tienda: FP = P ÷ √(P² + Q²), con P y Q promedio del período en ese horario; solo medidores no duplicados con P promedio ≥ 1 kW; hallazgo si < 0,90. Un hallazgo con la lista; `soles_mes` vacío (la multa ya la muestra `banco_condensadores`, B10; `datos` lo indica); certeza: confirmado | Chiller 1 0,73 · Chiller 2 0,76 · TF-BAHP 0,84 · TF-UMAS 1 0,44 · TF-UMAS 2 0,51 · TF-VM 0,14 · TG-TR2 0,82 · TD-FE 0,43 |
| `banco_condensadores` | fallas | Sin plano no se evalúa. Por cada banco del plano: su `padre` es un elemento unido a un medidor general no duplicado; los hijos son los medidores con ese general como `padre_id`, no duplicados. Para un tablero general con banco en el plano, con grupo "completo" (sección 4) y factor de potencia < 0,96 (P ÷ √(P² + Q²) con P y Q promedio en horario de tienda, como `factor_potencia`): compensación = Σ kVAr de hijos − kVAr del general, en horario de tienda, solo en los intervalos con dato del general y de todos los hijos. Capacidad = suma de los escalones del plano (si no hay, la del título; si las cifras del plano no coinciden, se usa la menor y se anota en `nota_certeza`) con `bank_capacity`. Hallazgo si la mediana < 60 % de la capacidad y algún recibo cobra reactiva (cargos `reactiva` > 0). Si el grupo no es completo (o el banco no tiene capacidad o su padre no tiene medidor general), no se evalúa: va en `datos.no_evaluados` del hallazgo y en el log (lo reporta `calidad_datos`, B11). Monto = multa mensual promedio con IGV (cargos `reactiva` de todos los recibos ÷ cantidad de recibos). Si fallan varios bancos, un hallazgo por banco y la multa solo en el del general con más `kvarh` del período (como `reparto_por_area`); los demás, `soles_mes` y ahorro vacíos. Certeza: confirmado; `nota_certeza`: "Rendimiento medido; la causa la confirma mantenimiento." más las cifras distintas del plano si las hay. Evidencia `serie` por hora del horario de tienda (medianas): lo que piden los hijos, lo que compensa y la capacidad. **Acción:** "Pide a mantenimiento revisar este equipo: {nombre del banco}"; quién: Mantenimiento; costo: "Bajo (revisión)"; ahorro al año = `soles_mes` × 12. **Urgencia:** `ya` | CA7.1 (banco de TG-TR2: FP 0,82; mediana 59,5 kVAr en 8 687 intervalos frente a 129 kVAR = 5 × 25,8, la menor de 220,8 / 216 / 129; 46 %; multa abr 1 354,63 · may 1 431,53 · jun 1 525,85 · jul 1 307,96 · ago 945,84 · set 1 151,82; promedio 1 286,27; ahorro 15 435. El banco de TG-TR1 no se evalúa: grupo no completo) |
| `equipo_apagado` | fallas | Medidores no duplicados con consumo típico (mediana de los promedios diarios en horario de tienda) > 20 kW; días con al menos 85 % de datos y promedio < 5 kW en ese horario. Un hallazgo por equipo; `soles_mes` vacío (el costo es menos frío, no plata); certeza: confirmado. **Acción:** "Pide a mantenimiento revisar por qué se apaga {medidor}" (el asesor lo pasa a lenguaje simple); quién: Mantenimiento; ahorro vacío. **Urgencia:** `este_mes` | CA7.2 (solo Chiller 2, 14 días) |
| `noches_anomalas` | fallas | Promedio de cada noche (horario cerrado; la noche pertenece al día en que empieza), solo noches con al menos 85 % de intervalos con dato; anómala si > 2 × mediana de las noches. Ahorro al mes = promedio, en los últimos 3 meses, de la energía nocturna por encima del percentil 10 de las noches × precio del último mes × tipo de cambio × 1,18. `soles_mes` = ese ahorro; certeza: confirmado, con `nota_certeza` de que es el máximo posible (cada noche como las mejores, con el percentil 10 y la parte de noches buenas de los últimos 3 meses calculados de los datos). En `datos`, el porcentaje de noches de 10 kW o menos por mes. **Acción:** "Revisa qué queda prendido con la tienda cerrada"; quién: Mantenimiento; ahorro al año = `soles_mes` × 12. **Urgencia:** `ya` | CA7.3 (183 noches válidas, mediana 37,3 kW, percentil 10 7,3 kW, 28 anómalas, peor 18 de mayo 153,7 kW; ahorro jul 2 544 · ago 2 793 · set 1 909; promedio 2 415) |
| `limite_contrato` | fallas | Meses con alguna demanda máxima del recibo ≥ 95 % de su propia potencia contratada: la de punta contra `potencia_contratada_punta_kw` y la de fuera de punta contra `potencia_contratada_fuera_punta_kw`; un solo hallazgo con la lista de meses; `soles_mes` vacío; certeza: confirmado. **Acción:** "Evalúa con tu proveedor si conviene ampliar la potencia contratada"; quién: Gerencia; ahorro vacío. **Urgencia:** `este_mes` | CA7.4 (676,52 kW en septiembre y 667,90 kW en junio son demandas máximas fuera de punta, frente a 686 kW contratados fuera de punta) |
| `cobro_vad` | fallas | Por mes: kW cobrados en el VAD de horario caro > 105 % de la demanda máxima de punta del recibo. El cargo se reconoce por palabras del concepto, sin mayúsculas ni tildes: "vad" y ("hp" o "punta"), sin "fuera" ni "hfp"; precio por kW = precio unitario o, si no viene, monto ÷ cantidad. Monto del mes = (kW cobrados − demanda máxima de punta) × precio por kW × 1,18. `soles_mes` = promedio de los meses afectados; total cobrado de más en `datos`. Certeza: probable. **Acción:** "Pide a tu proveedor que revise el cobro de {meses}"; quién: Gerencia; ahorro vacío (es una devolución, no un ahorro anual). **Urgencia:** `este_mes` | CA7.5 (abril 647 vs 559,46 kW, +15,6 %, S/ 1 575,28; mayo 647 vs 589,44 kW, +9,8 %, S/ 1 054,13; total S/ 2 629,41) |
| `equipos_en_paralelo` | acciones | Sin plano no se evalúa. Pares de elementos del plano de tipo `equipo` con el mismo `padre`, ambos unidos a un medidor no duplicado y con `potencia_diseno_kw`. En los intervalos del horario de tienda con dato de los dos: encendidos a la vez (> 20 kW cada uno) en > 75 % de ellos y cada uno con promedio < 40 % de su potencia de diseño. Un hallazgo por par; `soles_mes` vacío; certeza: probable, `nota_certeza` "A verificar con mantenimiento: puede que en las horas de más demanda se necesiten los dos." Evidencia `serie` por hora del horario de tienda: promedio de cada equipo y su potencia de diseño. **Acción:** "Prueba usar solo uno de estos equipos cuando hay poca carga: {nombres}"; quién: Mantenimiento; costo: "Bajo (prueba)"; ahorro vacío. **Urgencia:** `este_mes` | CA8.3 (Chiller 1 y 2: juntos 82,3 % de 8 702 intervalos; promedios 89,2 y 77,4 kW frente a 275 kW de diseño, 32,5 % y 28,1 %) |
| `plano_vs_real` | acciones | Sin plano no se evalúa. Elementos del plano unidos a un medidor no duplicado y con `potencia_diseno_kw`: hallazgo si diseño > 2 × máximo de 15 minutos medido. Un hallazgo con la lista (todos los comparados en `datos`); `soles_mes` vacío; certeza: probable si algún elemento listado está "a confirmar" en el plano (`nota_certeza` los nombra), si no confirmado. Evidencia `plano` en el orden del plano (`valor_medido` a 1 decimal, ,05 sube). **Acción:** "Usa lo que de verdad consumes, no el plano, al cambiar equipos o contratar potencia"; quién: Gerencia / mantenimiento; costo: "Sin costo (planificación)"; ahorro vacío. **Urgencia:** `planificar` | 10 elementos: TG-TR1 602,81/154,0 · TG-TR2 1 005,47/393,9 · TGE-TR1 237,39/74,0 · TF-BAHP 33,57/16,4 · TF-UMAS1 55,95/21,4 · TF-UMAS2 55,95/19,7 · SUBTD-TG-TR2 81,6/18,9 · TD-A4 86/37,5 · TD-A3 86/38,4 · TD-FE 104,75/29,6; probable |
| `sin_medir` | acciones | Por mes: medido = Σ `kwh` de los generales no duplicados; facturado = MWh del recibo × 1000; los meses con algún `kwh` vacío se saltan. Hallazgo si 1 − Σ medido ÷ Σ facturado > 10 %. `soles_mes` = promedio mensual de "sin medir" de `reparto_por_area` (`split_month`); certeza: confirmado. Evidencia `barras` en kWh por mes (facturado y medido). **Acción:** "Pon sensores en los circuitos que hoy no se miden"; quién: Mantenimiento; costo vacío (por cotizar); ahorro vacío. **Urgencia:** `planificar` | CA5.3 (sin medir 17,56 % del período; por mes 16,46–18,79 %; S/ 23 665 al mes) |
| `calidad_datos` | tecnico | Resultados de la limpieza (sección 4), sin acción ni monto, certeza confirmado; un hallazgo solo si hay algo que reportar: filas repetidas eliminadas y medidores duplicados (de `ingestion_summary`), suma de hijos ÷ general de cada grupo (intervalos con dato de todos: completo, suma de más > 105 % o incompleto), contadores no confiables (`kwh` o `kvarh` vacío), medidores con \|promedio\| < 0,1 kW, medidores sin unir al plano y bancos no evaluados (`evaluate_banks`). Evidencia `barras` en %: suma de hijos ÷ general por mes | CA5.1 (795 filas), CA5.2 (Red normal = Llave General TGE-TR1); TG-TR2 99,6 % · TG-TR1 108,3 % · TGE-TR1 20,7 %; TD-A3 `kvarh` abr–jun; Red de emergencia casi 0; BC-TG-TR1 no evaluado |

Orden del registro: los detectores nuevos van al final para no cambiar los ids
de los anteriores (Salaverry: hallazgos 1–9 de B9, B10 y B10b; 10
`equipos_en_paralelo`, 11 `plano_vs_real`, 12 `sin_medir`, 13 `calidad_datos`).

## 7. Agentes de IA

### Cliente (`agents/llm.py`)

Una sola interfaz para todos los proveedores:

```python
class LLMClient(Protocol):
    def complete(self, system: str, messages: list[Message],
                 images: list[bytes] | None = None,
                 tools: list[ToolSpec] | None = None,
                 response_model: type[BaseModel] | None = None,
                 detailed_images: bool = False) -> LLMResult: ...
```

Implementaciones: `GeminiClient`, `ClaudeClient`. Se elige con `LLM_PROVIDER`
(`get_llm_client(settings)`). Modelo con `LLM_MODEL`; si está vacío, se usa el
predeterminado del proveedor.

- **Tipos.** `Message` (rol `user` o `assistant`, texto, llamadas a herramientas
  y sus resultados), `ToolSpec` (nombre, descripción y esquema JSON de los
  parámetros), `ToolCall`, `TokenUsage` y `LLMResult` (texto, objeto validado si
  se pidió `response_model`, llamadas a herramientas, tokens, modelo, duración y
  el turno del asistente listo para agregarlo al historial). Las imágenes se
  adjuntan al último mensaje del usuario.
- **Imágenes con detalle** (`detailed_images=True`, lo usa el lector de plano).
  Gemini da a cada imagen un número fijo de tokens según su resolución (`high`
  = 1 120, el valor por defecto; `ultra_high` = 2 240) y reduce la imagen para
  que entre: con esta opción cada imagen va con `resolution: "ultra_high"`.
  Claude no cambia: cobra según el tamaño (unos ancho × alto / 750 tokens) y solo
  reduce imágenes de más de 2 576 px de lado o 3,75 MP; con más de 20 imágenes
  por solicitud, cada una debe medir hasta 2 000 × 2 000 px.
- **Tiempo y largo por agente.** `get_llm_client` acepta `timeout_s` y
  `max_output_tokens` para un agente que los necesite mayores (el lector de
  plano: 600 s y 32 000 tokens, porque devuelve decenas de elementos).
- **Salida estructurada.** Se envía el esquema JSON del modelo Pydantic al
  proveedor y la respuesta se valida con ese modelo. Si no cumple, error.
  - **Claude con esquemas grandes.** La salida estructurada de Claude tiene
    límites documentados por solicitud: hasta 24 campos opcionales y hasta 16
    campos que aceptan más de un tipo (`anyOf`, por ejemplo número o null). Si
    el esquema los supera, `ClaudeClient` no envía `output_config.format`: agrega
    al `system` el esquema JSON y la instrucción de responder solo con ese JSON,
    quita un bloque de código \`\`\`json si la respuesta lo trae y valida con el
    mismo modelo Pydantic. Si no es válido, lanza `LLMInvalidOutputError` (con
    qué campos fallaron, sin el contenido, y con los tokens de la llamada); el
    lector de recibos lo trata como un intento que no cuadra y usa su único
    reintento (§5). Gemini y los esquemas dentro de los límites no cambian.
- **Herramientas.** El cliente no ejecuta herramientas: devuelve las llamadas y
  quien lo usa (el chat) envía los resultados en el siguiente mensaje. El turno
  del asistente guarda el contenido original del proveedor (por ejemplo, las
  firmas de razonamiento) para reenviarlo tal cual.
- **Sin estado en el proveedor.** Cada llamada envía todo el historial (Gemini:
  `store=False`).
- **Tiempo y reintentos.** Tiempo máximo `LLM_TIMEOUT_S` por llamada y hasta
  `LLM_MAX_RETRIES` reintentos con espera creciente, solo ante errores
  temporales (demasiadas consultas por minuto, servidor ocupado o caído, red).
  Una cuota diaria agotada, una clave inválida o una solicitud mal formada no se
  reintentan. Los reintentos los hace `llm.py`, no los SDK.
- **Errores.** Todo error del proveedor se convierte en `LLMError` con un mensaje
  en español sin trazas, por ejemplo: "Se agotó la cuota diaria de la IA; intenta
  mañana o activa la facturación". Si falta la clave, el error aparece al llamar,
  no al arrancar la app (NF8).
- **Registro de tokens (NF4).** Cada llamada deja una línea en el log (proveedor,
  modelo, tokens de entrada, salida y razonamiento, duración y costo estimado en
  USD) y se acumula en el cliente (`calls`, `total_cost_usd()`). Nunca se
  registra la clave ni el contenido de los mensajes.

SDK oficiales: `google-genai` (API Interactions, `client.interactions.create`) y
`anthropic` (`client.messages.create` con `output_config.format`).

Modelos (precios estándar en USD por millón de tokens, entrada / salida;
revisados el 2026-11-30 en la documentación oficial):

| Proveedor | Modelo | Precio | Uso |
| --- | --- | --- | --- |
| `gemini` | `gemini-3.5-flash-lite` | 0,30 / 2,50 | **Predeterminado.** Desarrollo: el nivel gratuito permite 500 consultas al día. |
| `gemini` | `gemini-3.8-flash` | 0,75 / 3,75 hasta el 2026-12-31; 1,50 / 7,50 desde 2027 | Opción para la demo si se activa la facturación (el nivel gratuito permite solo 20 consultas al día). |
| `claude` | `claude-sonnet-5-5` | 2 / 10 | **Predeterminado** con `LLM_PROVIDER=claude` (unos USD 0,61 por sede). |

Para comparar proveedores con la misma pregunta:
`python -m scripts.probar_llm --proveedor gemini --modelo gemini-3.8-flash`.

### Agentes

| Agente | Entrada | Salida (validada con Pydantic) |
| --- | --- | --- |
| Lector de plano | Paso 1: vista general y texto del PDF de cada lámina. Paso 2: vista general, recortes de 1 280 px (200 ppp, 15 % de solape) y texto del PDF por recorte de las láminas de unifilar general (§2) | Paso 1: código, título, si es unifilar general y si es de otra obra, por lámina. Paso 2: los elementos de `PlanReadout` (identificadores, tipo, padre, **todas** las cifras, lámina, legible). No elige ni suma: Python calcula (§2.1). Un reintento por paso si no cuadra. Referencia para probarlo: `backend/tests/fixtures/plano_referencia.json` (lectura manual, F3). **Modelo recomendado: `claude-sonnet-5-5`** (`python -m scripts.leer_plano --proveedor claude`): el 2026-11-30 cumplió el criterio de B8 (45/45, USD 0,33 por sede); `gemini-3.5-flash-lite` no lo cumplió y `gemini-3.8-flash` respondió error 500 |
| Lector de recibos | Texto del PDF e imagen de cada página (150 ppp) | `BillReadout`: los datos de `BillData` sin `lleva_igv`, más las secciones del recibo (nombre, moneda, subtotal, IGV y total impresos), la sección de cada cargo y la unidad de su precio (`unidad_precio`). Python lo convierte a `BillData` (§5); si las secciones o el total no cuadran, un reintento con lo que no cuadró (§5) |
| Asesor | Hallazgos con sus cifras, glosario, reglas de lenguaje | Título, explicación y acción por hallazgo |
| Revisor de claridad | Textos del asesor + reglas | OK o lista de problemas |
| Chat | Pregunta + historial + herramientas | Respuesta + fuentes |

Herramientas del chat (funciones de Python): `resumen_sede`, `gasto_por_area`,
`gasto_por_mes`, `consumo_equipo(equipo, desde, hasta)`, `listar_hallazgos`,
`detalle_hallazgo(id)`, `cargos_recibo(mes)`.

**Chat (B16, `agents/chat.py` y `agents/chat_tools.py`).**

- **Herramientas.** Cada una devuelve JSON con cifras ya redondeadas como en las
  pantallas: soles enteros (`round_soles`), porcentajes enteros, precios con 2
  decimales. Lo técnico lleva la unidad en el nombre (`energia_kwh`,
  `precio_usd_mwh`, `promedio_kw`). Cada resultado trae su `fuente`.
  - `resumen_sede`: nombre, periodo, gasto total y promedio mensual, recuperable
    al año, número de fallas, tipo de cambio.
  - `gasto_por_area`: `por_area` de `/plata` y `es_estimado`.
  - `gasto_por_mes`: por recibo, electricidad, demanda, multas, otros y total en
    S/, más `energia_kwh` y `precio_usd_mwh`.
  - `consumo_equipo(equipo, desde, hasta)`: busca por nombre o código del plano,
    nombre del sensor o área. Devuelve `energia_kwh` (contadores mensuales) y
    `promedio_kw` y `maximo_kw` (intervalos de 15 minutos) entre los meses
    pedidos (`AAAA-MM`; sin meses, todo el periodo).
  - `listar_hallazgos`: id, título, S/ al mes, certeza y pantalla de cada
    hallazgo, más la urgencia y el ahorro anual de su acción. No incluye los de
    la pantalla técnica.
  - `detalle_hallazgo(id)`: título, explicación, certeza y nota, acción y los
    marcadores de B14. La evidencia va como resumen corto (la síntesis de B14),
    nunca como puntos de las series. En `precio_energia` también trae el precio
    base, el promedio de los meses afectados y cuántas `veces` es uno del otro.
  - `cargos_recibo(mes)`: cada cargo con su monto en S/ con IGV y el detalle
    técnico (cantidad, unidad, precio unitario, moneda), y el total del mes.

  Un dato inexistente (mes sin recibo, equipo desconocido, id ajeno) devuelve
  un error en lenguaje simple con lo que sí hay.
- **Ciclo.** Historial + pregunta → la IA pide herramientas → Python las ejecuta y
  devuelve los resultados → ... → respuesta en texto. Máximo **5 llamadas a la
  IA por pregunta**, contando el reintento de NF1. Si se agotan, se usa la
  respuesta segura.
- **NF1.** Python extrae las cifras de la respuesta (formato `143 799`, `127,52`)
  y comprueba que cada una aparezca en los resultados de las herramientas de esa
  pregunta o en la pregunta misma. Redondear sí vale: «114» por 114,01. Una
  cuenta nueva no vale. Las palabras doble, triple, mitad, etc. solo valen si
  una herramienta devolvió `veces`. Las cifras del historial no cuentan, porque
  las envía el cliente. Si falla, hay un reintento con la observación. Si vuelve
  a fallar, la respuesta segura dice que no tiene ese dato y va con `fuentes: []`.
- **Fuentes.** Las arma Python con la `fuente` de los resultados que aportaron
  alguna cifra de la respuesta. Si la respuesta no tiene cifras, se usan las de
  todas las herramientas consultadas sin error.
- **Moneda.** Los montos van en S/. El precio por unidad de electricidad va en
  dólares, como en el recibo (CA9.1).
- **Lenguaje.** Ante un «¿por qué?», el chat consulta primero
  `listar_hallazgos` y `detalle_hallazgo`. La electricidad usada se compara en
  palabras, sin cifra; «unidad» solo se usa para el precio por unidad. Un cambio
  de precio se explica con el promedio de los meses afectados frente al precio
  base y las `veces` de `detalle_hallazgo`. Python revisa dos cosas: que la
  respuesta tenga como máximo 4 frases (separadas por . ! ? … o salto de línea)
  y que no use los términos técnicos kWh, kW, MWh, kVAr, VAD, HVAC, UMA ni
  chiller. Si falla alguna, cuenta como una observación más del mismo reintento
  de NF1.
- **Modelo.** El chat tiene su propio proveedor y modelo: `CHAT_LLM_PROVIDER`
  (por defecto `claude`) y `CHAT_LLM_MODEL` (vacío = el predeterminado del
  proveedor, `claude-sonnet-5-5`). No usa `LLM_MODEL`. En la prueba real de B16,
  `gemini-3.5-flash-lite` no cumplió CA9.1 y Claude sí: USD 0,01–0,03 por pregunta;
  hasta unos USD 0,06 si Python obliga a un reintento por una cifra no
  verificada (NF4). Si falta la clave, responde 503 con el mensaje simple (§8).
- **Fuera de tema (CA9.2).** El chat responde que solo puede ayudar con la
  energía y los gastos de luz de las sedes.

Modelo recomendado para el asesor y el revisor: `claude-sonnet-5-5`.
Selección explícita: `redactar_textos --proveedor claude --modelo claude-sonnet-5-5`.
Sin estas opciones se respeta la configuración del proveedor, como en el lector de plano.

Instrucciones en `agents/prompts/*.md`. Las del asesor, revisor y chat incluyen
el glosario de la sección 10.

## 8. Contrato de la API

Base: `/api/v1`. JSON en español. Montos en soles salvo que el campo diga otra
cosa. Fechas ISO 8601. Errores: `{"error": "mensaje simple"}` con el código HTTP
adecuado.

Ejemplos completos con las cifras reales de Salaverry, uno por respuesta:
`specs/ejemplos_api/` (su `README.md` dice de dónde sale cada número y qué
textos son de ejemplo). Los modelos de respuesta están en
`backend/app/schemas/`; un campo que no esté en el contrato es error.
`backend/tests/test_ejemplos_api.py` comprueba que los ejemplos cumplen esta
sección.

**Números.** Montos en soles enteros (`round_soles`: al entero más cercano, ,5
sube); `porcentaje`, entero. Un monto anual se calcula con el monto mensual sin
redondear × 12 y recién después se redondea. Los puntos de la evidencia llevan
hasta 2 decimales.

**Montos que pueden faltar (`null`).** Solo estos campos:

| Campo | Cuándo es `null` | El frontend muestra |
| --- | --- | --- |
| `Hallazgo.soles_mes` | El hallazgo no tiene monto propio (por ejemplo `factor_potencia`, `equipo_apagado`, `limite_contrato`) | "Sin costo directo" |
| `Accion.ahorro_soles_anio` | No se conoce el ahorro | "Ahorro por estimar" |
| `Accion.costo` | Nadie lo estimó todavía | "Por cotizar" |
| `Accion.que_hacer`, `Accion.quien` | Falta el texto aprobado y el detector dejó vacío el campo base (D§3) | — |
| `Hallazgo.titulo`, `Hallazgo.explicacion` | El asesor (B14) aún no los redacta | Nada (la tarjeta muestra el monto y la certeza) |
| `SedeResumen.gasto_mensual_promedio` | La sede aún se procesa (o no tiene recibos) | Nada (se muestra el estado) |
| `SedeDetalle.periodo` | La sede no tiene recibos todavía | Nada |

**Textos de B14.** El asesor redacta un lote por sede. Ambos agentes reciben
marcadores con su significado, unidad y periodo, certeza, nota y una síntesis
de la evidencia. Las series quedan en Python. Los nombres visibles provienen
del plano y de las áreas. Los soles se muestran con espacios entre millares.
El costo de la acción se conserva directamente del detector. El reclamo por uso
de red tiene costo «Sin costo (reclamo)». Este costo fijo no afecta la huella
de los textos aprobados, ya que el asesor no lo redacta. Python sustituye los
marcadores por cifras del hallazgo o del horario de tarifa. El revisor comprueba
el texto final. Hasta dos devoluciones incluyen solo los hallazgos observados.
`python -m scripts.redactar_textos --sede <carpeta>` guarda el candidato en
`data/crudo/asesor/<carpeta>/textos.json`, con su aprobación o motivos de rechazo.
`--reemplazar` verifica la aprobación, cobertura y huella de las entradas de cada
hallazgo y escribe `data/procesado/<carpeta>/textos.json` sin IA. El archivo
guarda las plantillas revisadas para que Python valide y renderice al cargar.
`ediciones_manuales` registra los campos editados a mano por clave de hallazgo.
`huellas_recalculadas` registra, por clave de hallazgo, el motivo de una huella
recalculada sin IA (con `sources_for`) cuando cambió el hallazgo pero no sus
textos ni marcadores.
Si falta, `cargar_demo` avisa y deja la sede lista con título y explicación
nulos y la acción original del detector. Si existe pero es inválido, la carga
de esa sede falla antes de guardarla. El responsable siempre viene del detector.

**Errores de las rutas de una sede.** `404` si la sede no existe o el hallazgo
no es de esa sede. `409` ("La sede todavía se está procesando.") en `/plata`,
`/fallas`, `/acciones`, `/evidencia` y `/plano` si la sede no está "lista"
(`/sedes/{id}` sí responde, para mostrar el avance). `/chat` también devuelve
`404` y `409`. `POST /sedes` devuelve `400` si falta el nombre o un archivo, o
si un archivo no es del tipo pedido (el mensaje dice cuál).

**Nombres de áreas.** Un área es un medidor general (`reparto_por_area`) o
"Sin medir". En la API cada área tiene:

- `area`: nombre para mostrar; es lo que ve el gerente;
- `tablero`: código del tablero como aparece en el plano; `null` en "Sin medir"
  y en un general que no está en el plano.

Salaverry:

| `tablero` | `area` | Medidor general |
| --- | --- | --- |
| `TG-TR2` | Aire acondicionado | `TG-TR2 (TF-AA)` |
| `TG-TR1` | Tienda | `Llave general TG-TR1` |
| `TGE-TR1` | Emergencia | `Llave General TGE-TR1` |
| `null` | Sin medir | — |

Reglas:

- El mapeo de medidor a `tablero` y `area` está en
  `data/procesado/<sede>/areas.json` (§2) y lo aplica una sola función,
  `services/areas.py` (`area_for`), al armar la respuesta. Los detectores no
  cambian: siguen usando el nombre del medidor, también en `datos`.
- Un general sin mapeo: `area` = nombre del medidor, `tablero` = `null`.
- No se listan generales con menos de S/ 1 al mes (Salaverry: "Red de
  emergencia"). "Sin medir" siempre aparece.
- En la evidencia de un hallazgo, la serie o barra de un área se llama con su
  `area`.

### `GET /health`

Comprueba que la API está levantada. Responde `200`:

```json
{ "estado": "ok" }
```

### `GET /sedes`

```json
[
  {
    "id": 1,
    "nombre": "Oechsle Salaverry",
    "estado": "lista",
    "gasto_mensual_promedio": 143799,
    "recuperable_anio": 44420,
    "fallas": 5
  }
]
```

Ordenado por `recuperable_anio` descendente. `recuperable_anio` = suma de
`ahorro_soles_anio` de las acciones de la sede (las de ahorro desconocido no
suman). `fallas` = número de hallazgos de la pantalla "fallas". Valores reales
de Salaverry.

### `POST /sedes` (multipart/form-data)

Campos: `nombre` (texto), `consumo` (CSV o ZIP), `plano` (uno o más PDF/PNG/JPG),
`recibos` (uno o más PDF). Responde `202`:

```json
{ "id": 2, "estado": "procesando", "etapa": "consumo" }
```

El avance se consulta con `GET /sedes/{id}` (§2, "Agregar sede"). Errores `400`:
"Escribe el nombre de la sede.", "Falta el archivo de <consumo|plano|recibos>.",
"<archivo>: <qué tipo se esperaba>."

### `GET /sedes/{id}`

```json
{
  "id": 1,
  "nombre": "Oechsle Salaverry",
  "estado": "lista",
  "etapa": "listo",
  "error": null,
  "periodo": { "desde": "2026-04", "hasta": "2026-09" },
  "tipo_cambio": 3.45
}
```

`etapa`: `consumo` | `plano` | `recibos` | `analisis` | `textos` | `listo`.

### `GET /sedes/{id}/plata`

```json
{
  "total_periodo": 862792,
  "promedio_mensual": 143799,
  "por_area": [
    { "area": "Aire acondicionado", "tablero": "TG-TR2", "soles_mes": 62740, "porcentaje": 44 },
    { "area": "Tienda", "tablero": "TG-TR1", "soles_mes": 39330, "porcentaje": 27 },
    { "area": "Sin medir", "tablero": null, "soles_mes": 23665, "porcentaje": 16 },
    { "area": "Emergencia", "tablero": "TGE-TR1", "soles_mes": 18064, "porcentaje": 13 }
  ],
  "por_mes": [
    { "mes": "2026-04", "electricidad": 35604, "demanda": 49460, "multas": 1355, "otros": 15050, "total": 101469 }
  ],
  "hallazgos": [ /* objetos Hallazgo (ver /fallas) */ ],
  "es_estimado": true
}
```

- `por_area`: de `reparto_por_area`, de mayor a menor `soles_mes`; nombres según
  "Nombres de áreas".
- `por_mes`: un elemento por recibo (D§5, en soles enteros).
- `hallazgos`: los de pantalla "plata" **menos `reparto_por_area`** (sus cifras
  ya son `por_area` y `por_mes`; no se muestra como tarjeta). Mismo orden que
  `/fallas`.

### `GET /sedes/{id}/fallas`

Lista de `Hallazgo` ordenada por `soles_mes` descendente; los de `soles_mes`
`null` van al final:

```json
[
  {
    "id": 11,
    "detector": "banco_condensadores",
    "titulo": "El equipo que evita la multa trabaja a menos de la mitad",
    "explicacion": "Tu plano muestra un equipo para evitar la multa por desperdicio de electricidad en el aire acondicionado, pero solo rinde unos 59 de 129. Por eso pagas la multa todos los meses.",
    "soles_mes": 1286,
    "certeza": "confirmado",
    "nota_certeza": "Rendimiento medido; la causa la confirma mantenimiento.",
    "evidencia_url": "/api/v1/sedes/1/evidencia/11"
  }
]
```

### `GET /sedes/{id}/acciones`

```json
[
  {
    "id": 3,
    "hallazgo_id": 11,
    "que_hacer": "Pide a mantenimiento revisar el equipo que evita la multa del aire acondicionado",
    "quien": "Mantenimiento",
    "costo": "Bajo (revisión)",
    "ahorro_soles_anio": 15400,
    "urgencia": "ya"
  }
]
```

Orden (CA8.1): por urgencia (`ya` → `este_mes` → `planificar`) y, dentro de
cada urgencia, por `ahorro_soles_anio` de mayor a menor; las de ahorro
desconocido (`null`) van al final de su urgencia.

### `GET /sedes/{id}/evidencia/{hallazgo_id}`

Datos para graficar la prueba de un hallazgo:

```json
{
  "tipo": "serie",
  "titulo": "Lo que piden los equipos vs. lo que compensa el equipo antimulta",
  "unidad": "kVAr",
  "series": [
    { "nombre": "Piden los equipos", "puntos": [ { "x": "10:00", "y": 236 } ] },
    { "nombre": "Compensa hoy", "puntos": [ { "x": "10:00", "y": 59 } ] }
  ],
  "fuente": "Consumo de Zeia, abril a septiembre de 2026"
}
```

`tipo`: `serie` | `barras` | `recibo` (líneas del recibo) | `plano` (elementos del árbol).
Todos llevan `tipo`, `titulo` y `fuente`. Lo técnico (kW, kVAr) puede ir en
`unidad`: es el detalle, no el título de la tarjeta.

- **`serie`** (líneas en el tiempo) y **`barras`** (valores con etiqueta):
  mismo cuerpo. `unidad` es la de todos los `y`; cada serie tiene `nombre` y
  `puntos`; `x` es la etiqueta (texto: fecha, mes, hora o nombre), `y` un
  número (o `null` si falta el dato).

  ```json
  {
    "tipo": "barras",
    "titulo": "Sobre cuánta electricidad te cobraron el uso de la red en el horario caro",
    "unidad": "kW",
    "series": [
      { "nombre": "Cobrado en el recibo", "puntos": [ { "x": "2026-04", "y": 647.0 }, { "x": "2026-05", "y": 647.0 } ] },
      { "nombre": "Lo máximo que usaste", "puntos": [ { "x": "2026-04", "y": 559.46 }, { "x": "2026-05", "y": 589.44 } ] }
    ],
    "fuente": "Recibos de luz, abril a septiembre de 2026"
  }
  ```

  (Recortado a abril y mayo; los 6 meses están en
  `ejemplos_api/evidencia_barras.json`.)

- **`recibo`**: líneas del recibo. `concepto` es el texto original del recibo;
  `monto_soles`, el monto en soles con IGV (§5).

  ```json
  {
    "tipo": "recibo",
    "titulo": "El cargo por usar la red en el horario caro, en tu recibo",
    "lineas": [
      { "mes": "2026-04", "concepto": "VAD - Horas Punta", "monto_soles": 11642.77 },
      { "mes": "2026-05", "concepto": "VAD - Horas Punta", "monto_soles": 11848.9 }
    ],
    "fuente": "Recibos de luz, abril y mayo de 2026"
  }
  ```

- **`plano`**: elementos del plano frente a lo medido. `valor_diseno` sale del
  plano; `valor_medido`, de `consumo_15min` (por ejemplo el máximo de 15
  minutos), redondeado a 1 decimal (,05 sube); `null` si el elemento no tiene
  sensor. `unidad` vale para los dos valores.

  ```json
  {
    "tipo": "plano",
    "titulo": "Lo que dice el plano frente a lo máximo que se usó",
    "elementos": [
      { "elemento": "Chiller 1", "valor_diseno": 275, "valor_medido": 191.5, "unidad": "kW" },
      { "elemento": "Chiller 2", "valor_diseno": 275, "valor_medido": 193.9, "unidad": "kW" }
    ],
    "fuente": "Plano eléctrico (hoja IE-02) y consumo de Zeia, abril a septiembre de 2026"
  }
  ```

### `GET /sedes/{id}/plano`

```json
{
  "elementos": [
    { "id": "TR-2", "nombre": "Transformador del aire acondicionado", "tipo": "transformador",
      "padre": null, "potencia_diseno_kw": null, "capacidad_kva": 1250, "capacidad_kvar": null,
      "certeza": "confirmado" }
  ]
}
```

`capacidad_kva` solo en transformadores y `capacidad_kvar` solo en bancos de
condensadores (D§3); en los demás, `null`. `certeza`: `confirmado` |
`a_confirmar` (el plano trae dos cifras distintas o el elemento no se pudo leer
bien).

### `POST /sedes/{id}/chat`

```json
{ "mensaje": "¿Por qué pagué más en septiembre?", "historial": [ { "rol": "usuario", "texto": "..." } ] }
```

`rol`: `usuario` | `asistente`.

Respuesta:

```json
{ "respuesta": "Porque desde julio cada unidad de electricidad cuesta casi el triple que entre abril y junio...", "fuentes": ["Recibos de julio a septiembre"] }
```

`fuentes` las arma Python (§7). El historial usa solo los últimos 10 mensajes,
cada uno cortado a 1 000 caracteres. Errores:

| Caso | Código | Mensaje |
| --- | --- | --- |
| La sede no existe | 404 | "No encontramos esa sede." |
| La sede se está procesando | 409 | "La sede todavía se está procesando." |
| Pregunta vacía o de más de 1 000 caracteres | 400 | "Escribe una pregunta de hasta 1 000 caracteres." |
| La IA falla por un problema pasajero | 503 | "El chat está ocupado; intenta de nuevo en un minuto." |
| La IA no está disponible (sin clave, sin saldo, cuota diaria) | 503 | "El chat no está disponible por ahora. Las demás pantallas siguen funcionando." |

El detalle técnico del error de la IA solo queda en el log.

## 9. Frontend

Rutas (React Router):

| Ruta | Pantalla |
| --- | --- |
| `/` | Mis sedes (lista + botón "Agregar sede") |
| `/sedes/nueva` | Formulario para subir archivos + avance del procesamiento |
| `/sedes/:id` | Sede con 3 pestañas: "¿En qué se va tu plata?", "Lo que está fallando", "Qué hacer"; chat fijo en un panel lateral |
| `/estilo` | Solo en desarrollo: muestra el estilo y los componentes base (tarea F1b) |

- Datos: TanStack Query sobre las funciones de `src/api/`. Con
  `VITE_USE_MOCK=true`, `src/api/` devuelve los ejemplos de `src/api/mocks/`
  (mismo formato que la sección 8).
- Componentes clave: `SedeCard`, `GastoPorArea`, `GastoPorMes` (Recharts),
  `HallazgoCard` (con etiqueta de certeza), `EvidenciaModal`, `AccionItem`,
  `ChatPanel`, `UploadForm`, `ProgresoProcesamiento`.
- Estilo de detective (marca Sherwatt): las fallas se presentan como "casos" y la
  evidencia como "pistas", sin perder claridad.
- **El estilo visual lo decide el responsable del frontend** (colores, tipografía,
  logo, imágenes, distribución) y lo deja escrito en la sección "Estilo visual"
  de `AGENTS.md` (tarea F1b). Reglas fijas: las pantallas de esta sección,
  lenguaje simple, rojo = falla / ámbar = a verificar / verde = ahorro, y el
  monto en soles como lo más visible de cada tarjeta.
- **Montos que faltan** (§8): si `soles_mes` es `null`, la tarjeta dice
  **"Sin costo directo"**; si `ahorro_soles_anio` es `null`, **"Ahorro por
  estimar"**; si `costo` es `null`, **"Por cotizar"**. Nunca se muestra 0, "null"
  ni un espacio vacío en lugar del monto.
- **Áreas** (§8): se muestra `area` y, en letra pequeña, `tablero` cuando no es
  `null`.

## 10. Glosario para textos al gerente

| Término técnico | Cómo decirlo |
| --- | --- |
| Energía reactiva (exceso) | Multa por equipos que desperdician electricidad |
| Banco de condensadores | El equipo que evita esa multa |
| Demanda coincidente / hora punta | Cuánta electricidad usas a la vez entre 6 y 11 p.m., el horario más caro |
| HVAC, chiller, UMA | El aire acondicionado y sus equipos de frío |
| Diagrama unifilar | El plano eléctrico de la tienda |
| Potencia contratada | El límite de electricidad de tu contrato |
| Precio en USD/MWh | Cuánto te cobran por cada unidad de electricidad |
| Medidor / punto de medición | Sensor |
| Cargo VAD | Cargo por usar la red de la distribuidora |
| kW (demanda) | Cuánta electricidad usas a la vez |
| kWh / MWh (energía) | Cuánta electricidad usas en total |

## 11. Configuración (`.env`)

| Variable | Ejemplo | Uso |
| --- | --- | --- |
| `DATABASE_URL` | `sqlite:///./sherwatt.db` | Base de datos |
| `LLM_PROVIDER` | `gemini` | `gemini` o `claude` |
| `LLM_MODEL` | (vacío) | Modelo a usar; vacío = `gemini-3.5-flash-lite` o `claude-sonnet-5-5` según el proveedor (§7) |
| `LLM_TIMEOUT_S` | `120` | Segundos máximos de espera por llamada a la IA |
| `LLM_MAX_RETRIES` | `2` | Reintentos ante errores temporales de la IA |
| `CHAT_LLM_PROVIDER` | `claude` | Proveedor del chat: `gemini` o `claude` (§7) |
| `CHAT_LLM_MODEL` | (vacío) | Modelo del chat; vacío = `claude-sonnet-5-5` o `gemini-3.5-flash-lite` según `CHAT_LLM_PROVIDER` |
| `PLANO_LLM_PROVIDER` | `claude` | Proveedor del lector de plano en `POST /sedes` (§2, B15) |
| `PLANO_LLM_MODEL` | (vacío) | Modelo del lector de plano; vacío = el predeterminado del proveedor |
| `TEXTOS_LLM_PROVIDER` | `claude` | Proveedor del asesor y el revisor en `POST /sedes` (§2, B15) |
| `TEXTOS_LLM_MODEL` | (vacío) | Modelo del asesor y el revisor; vacío = el predeterminado del proveedor |
| `GEMINI_API_KEY` | — | Clave de Gemini |
| `ANTHROPIC_API_KEY` | — | Clave de Claude |
| `TIPO_CAMBIO` | `3.45` | S/ por USD |
| `DATA_DIR` | `../data` | Carpeta de datos procesados y crudos |
| `CORS_ORIGINS` | `http://localhost:5173` | Frontend permitido (varios, separados por coma) |

`LLM_MODEL`, `CHAT_LLM_MODEL`, `PLANO_LLM_MODEL`, `TEXTOS_LLM_MODEL` y las claves de IA son opcionales: la app y las pruebas arrancan con
ellas vacías (NF8). Si `DATA_DIR` es una ruta relativa, se resuelve respecto a la
carpeta `backend/`, no a la carpeta desde donde se ejecuta el comando. Lo mismo
vale para una ruta relativa de SQLite en `DATABASE_URL` (por ejemplo
`sqlite:///./sherwatt.db` queda en `backend/sherwatt.db`); las rutas absolutas,
la base en memoria y las URL de otros motores no cambian.

Frontend (`frontend/.env`): `VITE_API_URL=http://localhost:8000/api/v1`,
`VITE_USE_MOCK=true`.

## 12. Pruebas

- **Unitarias (backend):** limpieza (unidades, duplicados, medidores duplicados),
  facturación (total en soles, valor del kW) y cada detector, con los valores de
  `requirements.md`.
- **Datos de prueba:** un recorte del consumo de Salaverry (algunos días,
  incluidos 2026-08-01 y la noche del 2026-05-18) en `backend/tests/fixtures/`
  para pruebas rápidas; los valores completos se prueban contra la base de demo.
- **Agentes:** pruebas con respuestas grabadas (no llaman a la IA); una prueba
  manual con el proveedor real antes de la demo.
- **Frontend:** que cada pantalla renderice los ejemplos de `mocks/` y maneje
  carga, error y vacío.

## 13. Camino a producción (para el pitch)

- PostgreSQL gestionado (mismo código, otro `DATABASE_URL`).
- Cola de trabajos para procesar sedes y almacenamiento de objetos para archivos.
- Usuarios y permisos por empresa.
- Conexión directa con la plataforma de Zeia en lugar de subir archivos.
- Monitoreo continuo: correr los detectores cada día y avisar por correo o WhatsApp.
