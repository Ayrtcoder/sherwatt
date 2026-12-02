# AGENTS.md — Reglas del proyecto Sherwatt

Este archivo lo leen Claude Code y Codex antes de cualquier tarea. Si algo aquí
contradice una instrucción puntual, pregunta antes de actuar.

## 1. Qué es Sherwatt

Sherwatt, "el detective de tu energía", es una aplicación web para gerentes
generales de empresas con varias sedes. Por cada sede, el gerente sube tres
archivos (plano eléctrico, consumo exportado por Zeia y recibos de luz) y la app
le responde, en palabras simples:

1. ¿En qué se va tu plata?
2. ¿Qué está fallando?
3. ¿Qué hacer?

Además hay un chat para preguntas libres.

Proyecto del HACK[CIS] UNI 2026, track IA & Energía (sponsor: Zeia).

## 2. Cómo trabajamos (Spec-Driven Development)

Antes de escribir código, lee siempre:

- `specs/requirements.md`: qué debe hacer la app y cómo sabemos que está bien.
- `specs/design.md`: cómo se construye (arquitectura, datos, contrato de la API).
- `specs/tasks.md`: la lista de tareas. **Trabaja una tarea a la vez.**

Flujo de cada tarea:

1. Lee la tarea, los requisitos que cita y la sección del diseño que aplica.
2. Implementa solo lo que pide la tarea. Nada de funciones extra.
3. Escribe o actualiza sus pruebas.
4. Corre las pruebas y el linter.
5. Marca la tarea como hecha en `specs/tasks.md` (`- [x]`).
6. Si la tarea obliga a cambiar el diseño o el contrato de la API, **primero
   actualiza `specs/design.md`** y avisa en el mensaje del commit.

Si algo de la especificación no está claro o parece contradictorio, **pregunta
antes de inventar una solución**.

## 3. Reglas que no se negocian

1. **Los números los calcula Python, nunca la IA.** Los agentes de IA leen lo que
   no tiene formato fijo (plano y recibos) y explican resultados. Toda cifra que
   vea el gerente sale de código determinista y probado.
2. **Lenguaje simple para el gerente.** Todo texto visible para el usuario:
   - en soles (S/), no en kW, kWh ni kVAr; lo técnico va en el detalle;
   - frases cortas, sin siglas sin explicar (ver glosario en `specs/design.md`);
   - cada solución dice qué pasa, cuánto cuesta, qué hacer, quién lo hace y
     qué tan urgente es;
   - cada hallazgo muestra su certeza: "confirmado con datos" o
     "probable, a verificar".
3. **Funciona con cualquier sede.** Prohibido escribir en el código nombres,
   valores o fechas propios de Salaverry (por ejemplo `"TG-TR2"`, `686`,
   `"2026-08-01"`). Los datos de Salaverry solo aparecen en `data/` y en las
   pruebas.
4. **Cada hallazgo tiene evidencia.** Ningún hallazgo se guarda sin los datos
   que lo respaldan (serie, línea del recibo o elemento del plano).
5. **Nada de secretos en el repositorio.** Las claves van en `.env` (ignorado
   por Git). El repositorio es público (licencia MIT).

## 4. Estructura del repositorio

```
AGENTS.md            reglas (este archivo)
CLAUDE.md            importa este archivo
specs/               requisitos, diseño y tareas
backend/             API y lógica en Python
  app/
    main.py          crea la app FastAPI
    config.py        configuración desde .env (pydantic-settings)
    db.py            motor de base de datos (SQLModel)
    models/          tablas (SQLModel)
    schemas/         modelos de respuesta de la API (Pydantic)
    api/             rutas, una por recurso
    services/
      ingestion/     lectura y limpieza del consumo
      detectors/     un archivo por detector + registro
      billing/       cálculos con los cargos del recibo
      agents/        cliente de IA, lectores, asesor, revisor y chat
      pipeline.py    orquesta el procesamiento de una sede
  scripts/           tareas de línea de comandos (cargar demo, etc.)
  tests/
frontend/            React + Vite + TypeScript
  src/
    api/             cliente de la API
      mocks/         datos de ejemplo (VITE_USE_MOCK=true)
    types/           tipos que reflejan el contrato de la API
    pages/
    components/
data/
  procesado/<sede>/  datos ya procesados (sí van al repo)
  crudo/             archivos originales (NO van al repo)
```

## 5. Backend (Python)

- Python 3.11, FastAPI, SQLModel, pandas, pydantic-settings.
- Base de datos: SQLite en el prototipo (`DATABASE_URL` en `.env`). El código
  no debe depender de SQLite: nada de SQL específico de un motor. Así se pasa a
  PostgreSQL cambiando solo `DATABASE_URL`.
- Código en inglés (nombres de funciones, variables, clases). Comentarios y
  textos para el usuario en español.
- Tipado en todas las funciones públicas. Formato y linter: `ruff`.
- Pruebas con `pytest`. Cada detector tiene pruebas con los valores esperados
  de Salaverry que figuran en `specs/requirements.md`.
- Las rutas de la API no tienen lógica: llaman a `services/`.
- Errores: devolver mensajes claros en español y códigos HTTP correctos; nunca
  mostrar trazas al usuario.
- Logs con el módulo `logging`, no `print`.

Comandos (desde `backend/`):

```
python -m venv .venv && .venv\Scripts\activate
pip install -r requirements.txt
python -m scripts.cargar_demo      # crea sherwatt.db con los datos de Salaverry
uvicorn app.main:app --reload       # levanta la API en http://localhost:8000
pytest                              # pruebas
ruff check . && ruff format .       # linter y formato
```

## 6. Datos de consumo (formato de exportación de Zeia)

Reglas que el código de ingesta siempre aplica:

- Unidades: algunos medidores reportan la potencia en MW y otros en kW. Se
  detecta por medidor y todo se convierte a kW y kVAr.
- Filas duplicadas (mismo medidor y misma hora): se eliminan.
- Medidores que miden el mismo circuito (correlación ≥ 0,99 y diferencia media
  < 10 %; detalle en `specs/design.md` §4): se marcan como duplicados y no se
  suman dos veces.
- Minutos faltantes: no se rellenan con cero. Para energía total se usan los
  contadores acumulados.
- El CSV crudo nunca se guarda en la base: se procesa a intervalos de 15
  minutos (como mide el recibo) y se descarta.

## 7. Agentes de IA dentro de la app

- Todas las llamadas a modelos pasan por `backend/app/services/agents/llm.py`.
  Cada agente tiene su variable de proveedor (Gemini o Claude) y de modelo en
  `.env`: `LLM_PROVIDER`/`LLM_MODEL` (lector de recibos),
  `PLANO_LLM_PROVIDER`/`PLANO_LLM_MODEL`, `TEXTOS_LLM_PROVIDER`/`TEXTOS_LLM_MODEL`
  y `CHAT_LLM_PROVIDER`/`CHAT_LLM_MODEL` (ver `specs/design.md` §11).
- Las instrucciones (prompts) viven en archivos dentro de
  `services/agents/prompts/`, no mezcladas con el código.
- Las respuestas de los lectores (plano y recibos) se validan con modelos
  Pydantic y se guardan en `data/procesado/<sede>/` para no repetir llamadas.
- En el chat, el agente consulta herramientas (funciones de Python) para
  obtener números; nunca calcula por su cuenta.

## 8. Frontend (React)

- React + Vite + TypeScript estricto + Tailwind + shadcn/ui + Recharts.
- Todas las llamadas a la API están en `src/api/`. Ningún componente hace
  `fetch` directo.
- `src/api/` permite usar datos de ejemplo (`VITE_USE_MOCK=true`) con el mismo
  formato del contrato.
- Los tipos de `src/types/` reflejan exactamente el contrato de
  `specs/design.md`. Si el contrato cambia, los tipos cambian en el mismo
  commit.
- Todo texto visible sigue la regla de lenguaje simple.
- Cada pantalla maneja tres estados: cargando, error (mensaje claro) y vacío.
- Se prueba sin backend con `VITE_USE_MOCK=true` y `npm run dev`
  (http://localhost:5173).
- Nada se carga desde internet en tiempo de ejecución (fuentes, íconos,
  librerías): todo se instala con `npm`, para que la demo funcione sin
  conexión (NF5).

Comandos (desde `frontend/`):

```
npm install          # instala dependencias
npm run dev          # levanta la app en http://localhost:5173
npm run lint         # linter
npm run build        # compila para producción
```
- Imágenes e íconos: solo propios (logo), los íconos de la librería de shadcn/ui
  o de bancos con licencia libre. El repositorio es público (MIT): nada con
  derechos de autor.

### Estilo visual (lo completa el frontend en la tarea F1b)

El estilo lo decide el responsable del frontend. Todas las pantallas usan estos
valores a través del tema de Tailwind/shadcn y los componentes base. Ningún
componente usa colores sueltos.

- **Identidad:** Híbrido Sherwatt, en modo claro. Combina la formalidad
  corporativa de ZEIA, la frescura de Smart Energy y el tono de detective
  energético. Navegación superior horizontal y chat contextual lateral.
- **Color principal:** Active Teal `#007C83` para acciones. Deep Petrol
  `#123B43` para texto principal e identidad. Fondo `#F5F8F8`, superficie
  `#FFFFFF`, borde decorativo `#DDE7E7` y texto secundario `#52676C`.
  Energy Cyan `#00AEC5` y Smart Mint `#87DEC5` forman un gradiente discreto
  reservado para énfasis visual.
- **Colores con significado (fijos en toda la app):** rojo = falla,
  ámbar = a verificar, verde = ahorro. Critical `#C24141`, Warning `#B7791F`
  y Success `#16866B`, con variantes semánticas para texto cuando haga falta.
  Los estados se comunican con texto e iconografía lineal Lucide y se verifica
  el contraste WCAG AA y el foco visible.
- **Tipografía:** Plus Jakarta Sans para títulos e identidad. Inter para
  contenido y datos, con cifras tabulares para montos. Ambas fuentes son locales.
- **Tarjetas y espaciado:** escala de 4 px, con 8 px entre elementos
  relacionados, 12–16 px dentro de controles y tarjetas, y 24–32 px entre
  grupos. Radio de 8 px en controles y 12 px en tarjetas y paneles. Sombra
  suave cuando ayude a distinguir capas.
- **Jerarquía:** en cada tarjeta, el monto en soles es lo más grande.
- **Tono:** detective claro (las fallas son "casos", la evidencia son "pistas"),
  sin sacrificar la regla de lenguaje simple.

## 9. Git

- Ramas: `backend` (Ayrthon) y `frontend` (compañero). Se une a `main` cuando
  algo funciona y pasa sus pruebas.
- Commits pequeños y descriptivos, en español, con el código de la tarea:
  `B4: detector de equipo antimulta`.
- Nunca subir: `.env`, `*.db`, `data/crudo/`, `node_modules/`, `.venv/`.

## 10. Cuándo una tarea está terminada

- Hace lo que pide la tarea y cumple los criterios de aceptación citados.
- Tiene pruebas y pasan.
- `ruff` (backend) o `npm run lint` (frontend) sin errores.
- No rompe el contrato de la API, o el contrato se actualizó primero.
- Los textos para el gerente siguen la regla de lenguaje simple.
