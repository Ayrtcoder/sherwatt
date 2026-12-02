# Sherwatt — el detective de tu energía

Sherwatt es una aplicación web para gerentes de empresas con varias sedes. Por
cada sede se suben tres archivos: el plano eléctrico, el consumo exportado por
Zeia y los recibos de luz. La app responde en palabras simples y en soles:

1. **¿En qué se va tu plata?** Cuánto gasta cada área y cuánto se paga de más.
2. **¿Qué está fallando?** Los "casos" encontrados, cada uno con sus pistas
   (datos de consumo, línea del recibo o parte del plano) y su certeza:
   "confirmado con datos" o "probable, a verificar".
3. **¿Qué hacer?** Acciones ordenadas por urgencia: qué pasa, cuánto cuesta,
   qué hacer y quién lo hace.

También tiene un chat para preguntas libres sobre la sede.

**Los números los calcula Python, nunca la IA.** La IA solo lee lo que no tiene
formato fijo (plano y recibos) y redacta los textos. Toda cifra sale de código
probado.

Proyecto del HACK[CIS] UNI 2026, track IA & Energía (sponsor: Zeia). La sede de
ejemplo es Oechsle Salaverry, con datos de abril a septiembre de 2026.

## Cómo correrlo

Requisitos: Python 3.11 y Node.js 22.14 o más reciente. No hace falta conexión a
internet para la demo: fuentes e íconos están instalados en el proyecto.

### Backend (API)

Desde `backend/`:

```bash
python -m venv .venv
.venv\Scripts\activate            # Windows
# source .venv/bin/activate       # macOS / Linux
pip install -r requirements.txt
python -m scripts.cargar_demo     # crea sherwatt.db con los datos de Salaverry
uvicorn app.main:app --reload     # API en http://localhost:8000
```

Si PowerShell no deja activar el entorno (política de ejecución), usa su Python
directamente, sin activarlo:

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m scripts.cargar_demo
.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

La documentación interactiva queda en <http://localhost:8000/docs>.

### Frontend

Desde `frontend/`, con el backend ya levantado:

```bash
npm install
npm run dev                       # app en http://localhost:5173
```

Para ver la app sin backend, con datos de ejemplo:
`VITE_USE_MOCK=true npm run dev` (en PowerShell:
`$env:VITE_USE_MOCK="true"; npm run dev`).

### Pruebas

Desde `backend/` (con el entorno activado; si no, antepón
`.venv\Scripts\python.exe -m` a cada comando):

```bash
pytest
ruff check .
ruff format --check .
```

Desde `frontend/`:

```bash
node --test --test-isolation=none
npm run lint
npm run build
```

## Claves de IA (opcionales)

Sin claves **todo funciona** con Salaverry: pantallas, cifras, casos, pistas y
acciones. Solo dos cosas necesitan IA:

- **el chat**, y
- **leer archivos nuevos** al agregar una sede (plano, recibos y textos).

Para activarlas, copia `.env.example` como `backend/.env` y completa
`ANTHROPIC_API_KEY` y/o `GEMINI_API_KEY`. El archivo `backend/.env` nunca se
sube al repositorio.

Volver a subir los archivos de Salaverry no llama a la IA: la app reconoce los
archivos por su huella y reutiliza lo ya leído (unos 46 s, sin costo).

## Modelos por agente y costos medidos

Cada agente tiene su proveedor y modelo en `backend/.env`. Costos medidos con
Salaverry (USD):

| Agente | Qué hace | Modelo por defecto | Variable | Costo medido |
| --- | --- | --- | --- | --- |
| Lector de plano | Lee el plano y arma el árbol de tableros y equipos | `claude-sonnet-5-5` | `PLANO_LLM_PROVIDER` / `PLANO_LLM_MODEL` | 0,33 por sede |
| Lector de recibos | Lee las líneas de cada recibo | `gemini-3.5-flash-lite` | `LLM_PROVIDER` / `LLM_MODEL` | 0,064 por 6 recibos |
| Asesor y revisor | Redactan títulos, explicaciones y acciones | `claude-sonnet-5-5` | `TEXTOS_LLM_PROVIDER` / `TEXTOS_LLM_MODEL` | 0,22 por sede |
| Chat | Responde preguntas usando funciones de Python | `claude-sonnet-5-5` | `CHAT_LLM_PROVIDER` / `CHAT_LLM_MODEL` | USD 0,01–0,03 por pregunta; hasta unos USD 0,06 si Python obliga a un reintento por una cifra no verificada |

- **Sede nueva completa** (plano + 6 recibos + textos): unos **USD 0,61**.
- **Re-subir Salaverry**: **USD 0**, 46 s, sin IA (caché por huella).

## Estructura

```
backend/   API FastAPI, detectores, facturación y agentes de IA (Python)
frontend/  React + Vite + TypeScript
specs/     requisitos, diseño, contrato de la API y tareas
data/      datos procesados de Salaverry (los originales no se publican)
```

## Por qué agentes

Una sede entrega su información en formatos distintos: el consumo en CSV, el
plano eléctrico en PDF o imagen y los recibos en PDF. Leer el plano y los
recibos requiere entender documentos, así que lo hacen agentes de IA que
devuelven datos estructurados y validados por Python. Con esos datos,
detectores en Python calculan todas las cifras: la IA nunca inventa un número.
Después, un agente asesor redacta cada hallazgo en lenguaje simple, un revisor
comprueba que se entienda, y el chat responde preguntas usando herramientas que
consultan las cifras ya calculadas.

## Cómo se construyó

Con desarrollo guiado por especificaciones (`AGENTS.md` y `specs/`: ver
`specs/requirements.md`, `specs/design.md` y `specs/tasks.md`), usando Claude
Code y Codex como asistentes de programación.

## Licencia

MIT. Ver [LICENSE](LICENSE).
