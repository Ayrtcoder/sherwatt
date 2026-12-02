# Tareas — Sherwatt

Una tarea a la vez. Al terminarla: pruebas pasando, linter limpio y `- [x]`.
Cada tarea cita los requisitos (`R`, `CA`, `NF`) y la sección del diseño (`D§`).

Corte de funciones: **martes 1 de diciembre en la noche**. El miércoles 2 solo
video, láminas y entrega (hasta las 4:00 p.m.).

## Compartidas (los dos, domingo)

- [x] **S1. Repositorio base.** Repo público con licencia MIT, `AGENTS.md`,
  `CLAUDE.md`, `specs/`, `.gitignore` (`.env`, `*.db`, `data/crudo/`,
  `node_modules/`, `.venv/`), `.env.example`, carpetas `backend/`, `frontend/`,
  `data/procesado/`, `data/crudo/`. Ramas `backend` y `frontend`.
- [x] **S2. Revisar juntos el contrato de la API** (D§8) y acordar cambios antes
  de programar.

## Backend (Ayrthon, con Claude Code)

### Domingo noche

- [x] **B1. Esqueleto FastAPI.** `app/main.py`, `config.py` (pydantic-settings,
  variables de D§11), `db.py` (SQLModel, WAL en SQLite), CORS, prefijo
  `/api/v1`, `GET /health`. *NF6, NF7. D§1, D§11.*
- [x] **B2. Modelos de datos.** Tablas de D§3 con SQLModel e índice de
  `consumo_15min`. Script que crea las tablas. *D§3.*
- [x] **B3. Ingesta y limpieza del consumo.** `ingestion/`: leer CSV o ZIP por
  partes, duplicados, unidades, medidores duplicados, jerarquía, promedios de 15
  minutos, horarios de la sede. Pruebas con el recorte de `tests/fixtures/`.
  *R5, CA5.1, CA5.2. D§4.*
- [x] **B4. Datos procesados de Salaverry.** Correr B3 sobre el CSV completo con
  `python -m scripts.procesar_consumo` y guardar en `data/procesado/salaverry/`:
  `consumo_15min.csv.gz` (≈ 2,2 MB), `medidores.json`, `energia_mensual.csv` e
  `ingesta.json` (resumen: archivo de origen y su SHA-256, filas leídas, filas
  repetidas eliminadas y pares de medidores duplicados). Pruebas que verifican
  los valores del CSV completo solo con esos archivos, más una que compara con
  el CSV crudo si existe (si no, se salta). *R5, CA5.1, CA5.2, NF8. D§2, D§4.*

### Lunes

- [x] **B5. Facturación.** `billing/`: total en soles, valor del kW en horario
  caro, validación de suma de cargos. *R4, CA6.2. D§5.*
- [x] **B6. Cliente de IA.** `agents/llm.py` con `GeminiClient` y `ClaudeClient`,
  salida estructurada con Pydantic y registro de tokens. *NF4, NF7. D§7.*
- [x] **B7. Lector de recibos.** Prompt + agente + validación; guarda
  `recibos.json`. Probar con los 6 recibos. Hasta que exista, hay un
  `data/procesado/salaverry/recibos.json` provisional creado desde
  `tests/fixtures/recibos_referencia.json`: la salida del lector se compara
  contra él y luego lo reemplaza. *R4, CA4.1, CA4.2. D§2, D§7.*
  Hecho: `python -m scripts.leer_recibos` con `gemini-3.5-flash-lite` (6 recibos,
  1 reintento, USD 0,064); 0 diferencias que bloquean; cifras de detectores y
  `ejemplos_api` iguales antes y después de reemplazar.
- [ ] **precio_energia:** revisar el cálculo del precio de energía de julio a
  septiembre. Fuera del alcance de esta entrega.
- [x] **B8. Lector de plano.** PDF → imágenes (recortes) → árbol validado;
  vinculación con medidores; guarda `plano.json`. Tu compañero revisa el
  resultado con el plano. *R3, CA3.1, CA3.2. D§7.*
  B8a (respaldo): `services/plan/` (reglas y unión con medidores, D§2.1) y
  `python -m scripts.leer_plano --desde-referencia`, que arma `plano.json` desde
  `tests/fixtures/plano_referencia.json`; `cargar_demo` lo carga en `equipos` y
  `/plano` responde. Funciona con el respaldo hasta que la lectura con IA (B8b)
  cumpla su criterio.
  B8b (lectura con IA): el lector cumple el criterio con claude-sonnet-5-5 (45/45
  en una corrida, USD 0,33 por sede; flash-lite no cumple, gemini-3.8-flash dio
  error 500). Con su lectura los 13 hallazgos dan las mismas cifras. plano.json
  de la demo sigue siendo el de la referencia verificada; reemplazarlo cambiaría
  textos del contrato (pendiente).
- [x] **B9. Detectores de plata.** `reparto_por_area`, `precio_energia`,
  `causa_horario_caro`, `factor_potencia` + registro. Al guardar un hallazgo,
  rechazar en código la evidencia vacía (`{}`): la base solo rechaza que falte
  (regla 4 de AGENTS.md). *R6, CA4.3, CA6.1, NF9. D§6.*
- [x] **B10. Detectores de fallas.** `equipo_apagado`, `noches_anomalas`,
  `limite_contrato`, `cobro_vad`. *R7, CA7.2–CA7.5. D§6.*
- [x] **B10b. Detector `banco_condensadores`** (después de B8: necesita la
  capacidad del banco que sale del plano). *R7, CA7.1. D§6.*
  Hecho con el plano provisional de B8a: banco de TG-TR2 compensa 59,5 de
  129 kVAR (46 %), multa S/ 1 286 al mes, ahorro S/ 15 435 al año, urgencia
  `ya`. Va al final del registro (hallazgo 9, acción 6); los 8 detectores
  anteriores dan las mismas cifras.
- [x] **B11. Detectores de acciones.** `equipos_en_paralelo`, `plano_vs_real`,
  `sin_medir`, `calidad_datos`. *R8, CA8.3. D§6.*
  Hecho con el plano provisional de B8a, al final del registro (hallazgos 10–13,
  acciones 7–9); los 9 detectores anteriores dan las mismas cifras. Chillers juntos
  82,3 % del horario de tienda, 89,2 y 77,4 kW frente a 275 (`este_mes`); 10
  elementos del plano con diseño > 2 × lo medido (`planificar`); 17,56 % sin medir,
  S/ 23 665 al mes (`planificar`; CA5.3 corregido a 81–84 %); `calidad_datos` en la
  pantalla nueva `tecnico` (D§3), sin acción.
- [x] **B12. Script de demo.** `python -m scripts.cargar_demo` crea la base y carga
  Salaverry desde `data/procesado/salaverry/` sin llamar a la IA (usa los JSON
  guardados) y corre los detectores. *NF5, NF8.*
  Hecho: carga cada carpeta de `data/procesado/` con `sede.json`; si la base ya
  tiene sedes se detiene, salvo con `--reiniciar`. Agrega `sedes.carpeta` (con
  `site_folder`) y `equipos.codigo` (D§3).
- [x] **B13. Endpoints de lectura.** `GET /sedes`, `/sedes/{id}`, `/plata`,
  `/fallas`, `/acciones`, `/evidencia/{id}`, `/plano`, exactamente como D§8.
  `/acciones` se ordena por urgencia (ya → este mes → planificar) y, dentro de
  cada urgencia, por `ahorro_soles_anio` de mayor a menor, con las de ahorro
  desconocido al final. *R1, R6, R7, R8, CA8.1. D§8.*
  Hecho: `tests/test_api_sedes.py` compara con `specs/ejemplos_api/` (salvo
  textos de la IA). Hasta B14, `titulo` y `explicacion` vienen null (D§8);
  `/plano` vacío hasta B8.

### Martes (hasta el corte)

- [x] **B14. Asesor y revisor de claridad.** Redactan títulos, explicaciones y
  acciones a partir de los hallazgos; máximo 2 vueltas de revisión. *R10,
  CA8.2, CA10.1. D§7, D§10.*
- [x] **B15. Pipeline y "agregar sede".** `POST /sedes` con archivos, procesamiento
  en segundo plano por etapas, uso de caché, errores en lenguaje simple.
  *R2, CA2.1, CA2.2. D§2.*
  Hecho: `site_upload.py` (revisión y originales en `crudo/subidas/`), `pipeline.py`
  (etapas, errores, carga final en una transacción), `fingerprints.py` (caché por
  huella) y `scripts.registrar_huellas` (`huellas.json` de Salaverry). El plano
  también acepta PNG/JPG. Un reinicio deja en error las sedes a medias.
- [x] **B16. Chat.** Herramientas de D§7 + `POST /sedes/{id}/chat`. *R9, CA9.1,
  CA9.2.*
- [x] **B17. Prueba completa con Salaverry** y cambio al modelo de la demo
  (`LLM_PROVIDER`). Revisar costos (NF4) y tiempos (NF3).
  Lector de recibos (B7), comparación del 2026-11-30 con los 6 recibos
  (`python -m scripts.leer_recibos`). Decisión: `gemini-3.5-flash-lite` queda
  por defecto (`LLM_PROVIDER=gemini`) y `claude-sonnet-5-5` como respaldo.

  | | `gemini-3.5-flash-lite` | `claude-sonnet-5-5` |
  | --- | --- | --- |
  | Criterio B7 (diferencias que bloquean) | cumple (0) | cumple (0) |
  | Reintentos | 1 de 6 recibos | 0 |
  | Llamadas | 7 | 6 |
  | Tokens de entrada / salida | 33 666 / 21 545 | 66 680 / 20 261 |
  | Costo total | USD 0,064 | USD 0,336 |
  | Tiempo total | 55 s | 106 s |

  Las dos lecturas coinciden en montos, categoría, IGV, totales y fechas.
  Claude sigue mejor el prompt en cantidad y precio de cargos sin esas columnas.
  Con esquemas grandes, Claude responde con JSON en las instrucciones (D§7).
  Los dos cumplen el criterio; Gemini cuesta 5 veces menos y tarda la mitad.
  Las filas de cantidad × precio de más (FOSE) que marca el informe no bloquean.

  Hecho (prueba completa del 2026-12-01 en la laptop, backend y frontend reales):
  - Pantallas: lista de sedes, plata, fallas, acciones, evidencia y plano con
    las cifras de `specs/ejemplos_api/`.
  - Chat (CA9.1): respuestas con cifras de las herramientas y sus fuentes;
    USD 0,01–0,03 por pregunta; hasta unos USD 0,06 si Python obliga a un
    reintento por una cifra no verificada (`claude-sonnet-5-5`).
  - NF4: se cumple en el caso típico; con reintento puede superar USD 0,05.
  - Potencia activa negativa del sensor: recortada a 0 en la evidencia de
    equipo_apagado; recortar en la ingesta queda como mejora futura (cambiaría
    9 huellas de textos).
  - Agregar sede (CA2.1): los archivos de Salaverry vuelven a subirse y la
    sede queda lista en 46 s sin IA (caché por huella). Sede nueva estimada en
    unos USD 0,61 (plano 0,33; textos 0,22; recibos 0,064).
  - Título de `equipo_apagado` editado a mano (`ediciones_manuales`), validado
    con `redactar_textos --reemplazar`; en `ejemplos_api` y su copia en
    `frontend/src/api/mocks/` solo cambió ese texto.
  - `README.md` en la raíz para el jurado (cómo correrlo, claves opcionales,
    modelos y costos).
- [ ] **B18 (si sobra tiempo). Plano en DWG.** Convertir a DXF y extraer textos.
  *CA3.3.*

## Frontend (compañero, con Codex)

### Domingo noche

- [x] **F1. Esqueleto.** Vite + React + TypeScript estricto + Tailwind + shadcn/ui
  + React Router + TanStack Query; rutas de D§9; layout con la marca Sherwatt.
- [x] **F1b. Estilo visual de Sherwatt.** Definir y aplicar la identidad:
  - completar la sección "Estilo visual" de `AGENTS.md` (colores, tipografía,
    tarjetas, uso de colores con significado, tono "detective");
  - configurar el tema de Tailwind/shadcn con esos valores (variables CSS);
  - crear los componentes base que usan todas las pantallas: `Layout` (barra
    superior con logo y nombre), `MontoSoles` (número grande en S/),
    `EtiquetaCerteza` (confirmado / a verificar), `Tarjeta`, `EstadoCarga`,
    `EstadoError`, `EstadoVacio`;
  - una página `/estilo` (solo en desarrollo) que muestre todos los componentes
    para revisarlos de un vistazo;
  - mostrarle `/estilo` a Ayrthon (5 minutos) antes de empezar las pantallas.
  El estilo lo decide el responsable del frontend; puede pasarle a Codex bocetos
  o referencias como imagen, indicando qué tomar de cada una.
  Validación visual bajo el criterio de diseño delegado por Ayrthon, con
  pruebas manuales y auditoría técnica satisfactorias. Esta validación
  sustituyó la presentación de cinco minutos.
  *R10, NF1. D§9, D§10.*
- [x] **F2. Tipos y cliente de API.** `src/types/` según D§8; `src/api/` con
  `VITE_USE_MOCK`; ejemplos en `src/api/mocks/` con las cifras de Salaverry.
  Los mocks permiten simular, con una opción fácil de cambiar: espera de 1–2 s
  (cargando), respuesta de error, sede sin fallas (vacío) y sede en estado
  "procesando" en cada etapa. *D§8, D§9.*
  Las 13 evidencias mock ya están disponibles. En F6 se completaron con
  respuestas de la API local sobre los datos procesados de la demo.
- [x] **F3. Revisar el plano.** Validar con las 7 hojas los tableros,
  transformadores y bancos de condensadores (apoya a B8). Hecha por Ayrthon:
  `backend/tests/fixtures/plano_referencia.md`.

### Lunes

- [x] **F4. Mis sedes.** Lista ordenada por plata recuperable, estados y botón
  "Agregar sede". *R1.*
- [x] **F5. "¿En qué se va tu plata?"** Gasto por área, gráfico mensual por tipo de
  cobro, aviso de "estimado". *R6.*
  Pendientes de F5: validación con el backend real en F10 y revisión con lector
  de pantalla en F11.
- [x] **F6. "Lo que está fallando".** `HallazgoCard` como "caso" con etiqueta de
  certeza y botón de evidencia ("pistas") que abre `EvidenciaModal`. *R7.*
- [x] **F7. "Qué hacer".** Acciones agrupadas por urgencia, con quién, costo y
  ahorro. *R8.*
  Verificación aprobada: 20 pruebas, `npm run build`, `npm run lint` y
  `git diff --check`. La validación con el backend real queda para F10.

### Martes (hasta el corte)

- [x] **F8. Agregar sede.** Formulario de subida y avance por etapas. *R2.*
  Verificado con la API simulada, que identifica los resultados como «Datos de
  demostración». Pasaron las 23 pruebas (`node --test --test-isolation=none`),
  `npm run build` y `npm run lint`.
  La carga con archivos reales de Salaverry (CA2.1) y la detección de un ZIP sin
  CSV en el servidor (CA2.2) dependen de B15 y quedan pendientes para F10.
- [x] **F9. Chat.** Panel lateral con historial y fuentes. *R9.*
  Pasaron las 28 pruebas (`node --test --test-isolation=none`), `npm run build`,
  `npm run lint` y `git diff --check`. Se verificó el chat en Edge a 320 y
  1280 px. En la demostración, la respuesta preparada se muestra únicamente en
  la sede del ejemplo.
- [x] **F10. Conectar con la API real** (`VITE_USE_MOCK=false`) y probar cada
  pantalla con Salaverry.
  - `frontend` incorporó `origin/main` (`ea9fa7b`) por avance rápido. B15 y
    B16 están implementadas. B17 cerrada.
  - `scripts.cargar_demo` aceptó las huellas de `textos.json` y cargó Salaverry
    con sus 13 hallazgos en una base SQLite de prueba, con una copia de los
    datos procesados. API en `http://127.0.0.1:8002/api/v1` y frontend real en
    `http://localhost:5173`.
  - API real verificada: salud, listado, detalle, gasto, fallas, acciones,
    plano y las 11 evidencias asociadas a hallazgos o acciones de las pestañas.
    En Edge a 320 y 1280 px se cotejaron las cifras, orden, textos, gráficos,
    fuentes y navegación cruzada con las respuestas HTTP. El cliente existente
    fue compatible sin cambios de código o contrato.
  - B16: se verificaron el envío, la espera, el 503 previsto sin clave, el
    reintento y la persistencia del estado al cambiar de pestaña. Quedan
    pendientes la respuesta real con fuentes, el historial de una
    conversación exitosa y CA9.1/CA9.2 hasta configurar `ANTHROPIC_API_KEY`
    para el proveedor Claude del chat.
  - B15 local: el formulario envió multipart y recibió 202. Se comprobó el
    paso por consumo y el error de ZIP sin CSV (CA2.2) con documentos de
    prueba, además del 400 para datos faltantes. Se retiró únicamente el
    registro «Prueba aislada ZIP sin CSV» de la base de prueba tras
    confirmar sus archivos y que carecía de datos dependientes. Las pruebas
    de backend verifican el camino exitoso con caché y archivos sintéticos. En este
    equipo faltan el CSV o ZIP original de Zeia, el plano y los recibos
    originales de Salaverry para validar la coincidencia con `huellas.json`,
    el procesamiento completo y la navegación al análisis (CA2.1).
  - Prueba reportada por Ayrthon en su laptop, según la confirmación recibida:
    pantallas, chat y Agregar sede con la API real. La validación local del
    alta exitosa y del chat con respuestas y fuentes reales sigue pendiente.
  - Un fallo de conexión en modo real muestra el error y permite reintentar
    sin cambiar a la demo. Modo mock verificado en `http://127.0.0.1:5181`.
    Las pruebas cubren la variante de evidencia de recibo, ausente entre las
    11 evidencias reales verificadas, y las respuestas de ejemplo del chat.
  - Verificación local final: 33 pruebas de frontend, build, lint y
    `git diff --check`. Pruebas de backend enfocadas en registro, pipeline,
    huellas y chat: 32 aprobadas y una omitida por falta de datos crudos.
  - Cerrada el 2026-12-01 en la prueba completa de B17: pantallas, chat con
    respuestas y fuentes reales y Agregar sede (46 s sin IA) con la API real.
- [ ] **F11. Revisión de claridad visual.** Cada texto sin siglas, montos en
  soles, estados de carga, error y vacío. *R10, NF1.*
  Tras la revisión visual, Mis sedes dedica el hero a la marca y ubica la
  tarjeta «Agregar sede» al final de la cuadrícula de establecimientos.
  El formulario presenta el nombre en un bloque compacto, separado de
  los documentos de la investigación.
  Refinamiento visual aprobado. Se aplicaron las correcciones finales:
  soles con espacios y sin decimales, fechas legibles sin cambio de día y
  cabecera y caja del chat separadas del área de mensajes. Según el criterio
  confirmado por Ayrthon, Fallas y Qué hacer comparan el menor promedio
  diario medido con el consumo típico del mismo registro. La potencia
  negativa del sensor se muestra como 0; se conservan el detalle técnico
  y la ausencia de comparación si falta la referencia. Mis sedes muestra «Análisis pendiente» o
  «Análisis no disponible» para sedes aún sin analizar, y conserva los
  ceros legítimos de las sedes listas.

  Se verificaron teclado, foco, estructura accesible, montos, estados,
  pistas y formulario en Edge. En la revisión final a 320 y 1280 px se
  comprobó el acceso a Salaverry desde «Ver análisis», las tres pestañas,
  las pistas y la comparación corregida. Se verificó el chat con ocho
  turnos, fuentes y desplazamiento en el mock explícito. F11 queda abierta
  para la prueba manual con lector de pantalla y la revisión local del alta exitosa y de
  una respuesta real del chat con fuentes. Para una ampliación posterior,
  coordinar con backend los campos de empresa, tipo de establecimiento,
  ubicación, superficie y horarios de atención.
- [ ] **F12 (si sobra tiempo). Simulador "¿Y si…?"** con ahorro en vivo.

## Entrega (miércoles 2, hasta las 4:00 p.m.)

- [x] **E1. README.** Qué es Sherwatt, cómo correrlo (incluye `cargar_demo`),
  qué hace cada agente, con qué se construyó (Claude Code, Codex, SDD) y por qué
  la solución necesita agentes.
- [ ] **E2. Video de 1 minuto.** Problema → la sede → plata → fallas → qué hacer →
  pregunta en el chat.
- [ ] **E3. Láminas (máximo 7, PDF).** Problema · datos cruzados · hallazgos ·
  solución y agentes · demo · impacto y escalabilidad · equipo y siguiente paso.
- [ ] **E4. Revisión final del repositorio.** Sin secretos, pruebas pasando,
  `cargar_demo` funciona en una computadora limpia.
- [ ] **E5. Entregar** en la página "Mi equipo".
