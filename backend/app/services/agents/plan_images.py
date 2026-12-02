"""Láminas del plano como imágenes para el lector de plano (D§2 paso 2, D§7).

Cada página de un PDF es una lámina. Se dibuja a 200 ppp en escala de grises y
se arma:
- una vista general (lado largo de 1 568 px) para ubicar las partes;
- recortes de 1 280 × 1 280 px con 15 % de solape, para que el texto chico se
  lea sin que el proveedor reduzca la imagen. Los recortes casi en blanco no se
  envían;
- el texto que trae el PDF (si lo trae), con su posición, para mandarlo con cada
  recorte.
Nada de esto depende de la sede: todas las medidas están aquí.
"""

import io
import math
from dataclasses import dataclass, field

import pypdfium2 as pdfium
from PIL import Image

from app.services.agents.llm import estimate_cost
from app.services.agents.pdf_pages import MSG_BAD_PDF, MSG_EMPTY_PDF, PDF_POINTS_PER_INCH

RENDER_DPI = 200
TILE_PX = 1280
OVERLAP = 0.15
STEP_PX = round(TILE_PX * (1 - OVERLAP))  # 1 088 px
OVERVIEW_PX = 1568
DARK_LEVEL = 128  # un píxel más oscuro que esto (0-255) es tinta
MIN_INK = 0.002  # recortes con menos tinta (0,2 % de sus píxeles) no se envían

# Tokens por imagen (D§7). Claude: ancho × alto / 750, tras reducir a 2 576 px de
# lado y 3,75 MP. Gemini con detailed_images: 2 240 por imagen, sin importar el tamaño.
CLAUDE_MAX_SIDE = 2576
CLAUDE_MAX_PIXELS = 3_750_000
CLAUDE_PIXELS_PER_TOKEN = 750
GEMINI_DETAILED_TOKENS = 2240
CHARS_PER_TOKEN = 4  # aproximación para el texto


@dataclass(frozen=True)
class TextLine:
    """Un texto del PDF y su caja, en píxeles de la imagen (origen arriba a la izquierda)."""

    text: str
    x0: float
    y0: float
    x1: float
    y1: float

    @property
    def center(self) -> tuple[float, float]:
        return ((self.x0 + self.x1) / 2, (self.y0 + self.y1) / 2)


@dataclass(frozen=True)
class Tile:
    """Un recorte de la lámina."""

    row: int  # desde 1
    col: int  # desde 1
    x0: int
    y0: int
    x1: int
    y1: int
    png: bytes
    ink: float  # fracción de píxeles oscuros
    texts: list[str] = field(default_factory=list)  # texto del PDF dentro del recorte

    @property
    def name(self) -> str:
        return f"f{self.row}-c{self.col}"

    @property
    def label(self) -> str:
        return f"recorte {self.name}: x {self.x0}–{self.x1}, y {self.y0}–{self.y1} px"


@dataclass(frozen=True)
class SheetImages:
    """Una lámina lista para el lector."""

    archivo: str  # nombre del archivo (y la página, si el PDF tiene varias)
    width: int
    height: int
    overview: bytes  # PNG, lado largo de OVERVIEW_PX
    overview_size: tuple[int, int]
    lines: list[TextLine]  # texto del PDF (vacío si la lámina es una imagen)
    tiles: list[Tile]  # solo los que tienen tinta
    blank_tiles: int  # recortes que no se envían

    @property
    def text(self) -> str:
        return "\n".join(line.text for line in self.lines)


def _png(image: Image.Image) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format="PNG", optimize=True)
    return buffer.getvalue()


def tile_origins(length: int, tile: int = TILE_PX, step: int = STEP_PX) -> list[int]:
    """Inicio de cada recorte a lo largo de un lado; el último se alinea con el borde."""
    if length <= tile:
        return [0]
    count = math.ceil((length - tile) / step) + 1
    origins = [i * step for i in range(count - 1)]
    return [*origins, length - tile]


def ink_ratio(image: Image.Image) -> float:
    """Fracción de píxeles oscuros de una imagen en escala de grises."""
    histogram = image.histogram()
    dark = sum(histogram[:DARK_LEVEL])
    return dark / max(1, image.width * image.height)


def _text_lines(page: pdfium.PdfPage, scale: float) -> list[TextLine]:
    textpage = page.get_textpage()
    _, height = page.get_size()
    lines: list[TextLine] = []
    for index in range(textpage.count_rects()):
        left, bottom, right, top = textpage.get_rect(index)
        text = " ".join(textpage.get_text_bounded(left, bottom, right, top).split())
        if text:
            lines.append(
                TextLine(
                    text=text,
                    x0=left * scale,
                    y0=(height - top) * scale,
                    x1=right * scale,
                    y1=(height - bottom) * scale,
                )
            )
    return lines


def make_tiles(image: Image.Image, lines: list[TextLine]) -> tuple[list[Tile], int]:
    """Recortes con tinta (con el texto del PDF cuyo centro cae dentro) y cuántos
    quedaron en blanco."""
    tiles: list[Tile] = []
    blank = 0
    xs, ys = tile_origins(image.width), tile_origins(image.height)
    for row, y0 in enumerate(ys, start=1):
        for col, x0 in enumerate(xs, start=1):
            x1, y1 = min(x0 + TILE_PX, image.width), min(y0 + TILE_PX, image.height)
            crop = image.crop((x0, y0, x1, y1))
            ink = ink_ratio(crop)
            if ink < MIN_INK:
                blank += 1
                continue
            texts = [
                line.text
                for line in lines
                if x0 <= line.center[0] < x1 and y0 <= line.center[1] < y1
            ]
            tiles.append(Tile(row, col, x0, y0, x1, y1, _png(crop), ink, texts))
    return tiles, blank


MSG_BAD_IMAGE = "La imagen no se puede abrir o está dañada."
IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg")


def _sheet(archivo: str, image: Image.Image, lines: list[TextLine]) -> SheetImages:
    overview = image.copy()
    overview.thumbnail((OVERVIEW_PX, OVERVIEW_PX))
    tiles, blank = make_tiles(image, lines)
    return SheetImages(
        archivo=archivo,
        width=image.width,
        height=image.height,
        overview=_png(overview),
        overview_size=overview.size,
        lines=lines,
        tiles=tiles,
        blank_tiles=blank,
    )


def render_image(data: bytes, name: str) -> SheetImages:
    """Una imagen (PNG o JPG) como lámina: escala de grises, sin texto del PDF.
    Lanza ValueError con un mensaje en español."""
    try:
        with Image.open(io.BytesIO(data)) as opened:
            image = opened.convert("L")
    except (OSError, ValueError, Image.DecompressionBombError):
        raise ValueError(MSG_BAD_IMAGE) from None
    return _sheet(name, image, [])


def render_pdf(pdf: bytes, name: str, dpi: int = RENDER_DPI) -> list[SheetImages]:
    """Cada página del PDF como lámina. Lanza ValueError con un mensaje en español."""
    try:
        document = pdfium.PdfDocument(pdf)
    except pdfium.PdfiumError:
        raise ValueError(MSG_BAD_PDF) from None
    try:
        if len(document) == 0:
            raise ValueError(MSG_EMPTY_PDF)
        sheets: list[SheetImages] = []
        scale = dpi / PDF_POINTS_PER_INCH
        for index in range(len(document)):
            page = document[index]
            image = page.render(scale=scale, grayscale=True).to_pil().convert("L")
            lines = _text_lines(page, scale)
            archivo = name if len(document) == 1 else f"{name} (página {index + 1})"
            sheets.append(_sheet(archivo, image, lines))
        return sheets
    finally:
        document.close()


# --- Estimación de tokens (antes de llamar a la IA) -------------------------------------


def claude_image_tokens(width: int, height: int) -> int:
    """Tokens que cobra Claude por una imagen (D§7)."""
    scale = min(1.0, CLAUDE_MAX_SIDE / max(width, height))
    scale = min(scale, math.sqrt(CLAUDE_MAX_PIXELS / (width * height)))
    return math.ceil(width * scale * height * scale / CLAUDE_PIXELS_PER_TOKEN)


def image_tokens(provider: str, sizes: list[tuple[int, int]]) -> int:
    """Tokens de entrada de un grupo de imágenes con detailed_images=True."""
    if provider == "claude":
        return sum(claude_image_tokens(w, h) for w, h in sizes)
    return GEMINI_DETAILED_TOKENS * len(sizes)


def text_tokens(text: str) -> int:
    return math.ceil(len(text) / CHARS_PER_TOKEN)


@dataclass(frozen=True)
class CallEstimate:
    """Estimación de una llamada (sin reintento)."""

    images: int
    input_tokens: int
    output_tokens: int  # supuesto: lo que se espera que devuelva

    def cost(self, model: str) -> float | None:
        return estimate_cost(model, self.input_tokens, self.output_tokens)


def sizes_for_reading(sheets: list[SheetImages]) -> list[tuple[int, int]]:
    """Tamaño de cada imagen del paso 2: la vista general y los recortes de cada lámina."""
    sizes: list[tuple[int, int]] = []
    for sheet in sheets:
        sizes.append(sheet.overview_size)
        sizes.extend((t.x1 - t.x0, t.y1 - t.y0) for t in sheet.tiles)
    return sizes
