"""B8b: láminas del plano a imágenes (vista general, recortes y texto). Sin IA."""

import io

import pytest
from PIL import Image

from app.services.agents.plan_images import (
    GEMINI_DETAILED_TOKENS,
    OVERVIEW_PX,
    STEP_PX,
    TILE_PX,
    TextLine,
    claude_image_tokens,
    image_tokens,
    make_tiles,
    render_pdf,
    tile_origins,
)
from tests.agents.fakes import PNG_SIGNATURE, drawing_pdf


@pytest.mark.parametrize("length", [500, TILE_PX, TILE_PX + 1, 3000, 6623])
def test_tiles_cover_the_whole_side_with_overlap(length: int) -> None:
    origins = tile_origins(length)
    assert origins[0] == 0
    assert origins[-1] + TILE_PX >= length
    if length > TILE_PX:
        assert origins[-1] + TILE_PX == length  # el último se alinea con el borde
    steps = [b - a for a, b in zip(origins, origins[1:], strict=False)]
    assert all(0 < step <= STEP_PX for step in steps)  # solape de al menos 15 %
    assert STEP_PX == 1088


def test_a1_sheet_at_200_dpi_gives_30_tiles() -> None:
    assert (len(tile_origins(6623)), len(tile_origins(4678))) == (6, 5)


def test_render_gives_overview_and_inked_tiles() -> None:
    [sheet] = render_pdf(drawing_pdf([(3000, 2000, True)]), "plano.pdf")
    assert sheet.archivo == "plano.pdf"
    assert abs(sheet.width - 3000) <= 1 and abs(sheet.height - 2000) <= 1
    assert max(sheet.overview_size) == OVERVIEW_PX
    assert sheet.overview.startswith(PNG_SIGNATURE)
    assert len(sheet.tiles) == 3 * 2 and sheet.blank_tiles == 0
    for tile in sheet.tiles:
        assert tile.png.startswith(PNG_SIGNATURE)
        assert tile.x1 - tile.x0 == tile.y1 - tile.y0 == TILE_PX
        with Image.open(io.BytesIO(tile.png)) as image:
            assert image.mode == "L" and image.size == (TILE_PX, TILE_PX)
    assert sheet.lines == []  # PDF de imágenes: sin texto


def test_blank_tiles_are_not_sent() -> None:
    [sheet] = render_pdf(drawing_pdf([(3000, 2000, False)]), "plano.pdf")
    assert [t.name for t in sheet.tiles] == ["f1-c1"]
    assert sheet.blank_tiles == 5


def test_each_page_is_a_sheet() -> None:
    sheets = render_pdf(drawing_pdf([(800, 600, True), (800, 600, True)]), "x.pdf")
    assert [s.archivo for s in sheets] == ["x.pdf (página 1)", "x.pdf (página 2)"]
    assert all(len(s.tiles) == 1 for s in sheets)  # más chica que un recorte


def test_pdf_text_goes_to_the_tiles_that_contain_its_center() -> None:
    image = Image.new("L", (2500, TILE_PX), 0)  # columnas en x = 0, 1088 y 1220
    lines = [
        TextLine("A", 10, 10, 30, 20),  # solo en f1-c1
        TextLine("B", 1150, 10, 1170, 20),  # en el solape de f1-c1 y f1-c2
        TextLine("C", 2400, 1200, 2450, 1210),  # solo en f1-c3 (alineado con el borde)
    ]
    tiles, blank = make_tiles(image, lines)
    assert blank == 0
    assert {t.name: t.texts for t in tiles} == {
        "f1-c1": ["A", "B"],
        "f1-c2": ["B"],
        "f1-c3": ["C"],
    }


def test_bad_pdf_is_rejected() -> None:
    with pytest.raises(ValueError, match="no es un PDF válido"):
        render_pdf(b"no es un pdf", "x.pdf")


def test_token_estimates() -> None:
    assert claude_image_tokens(TILE_PX, TILE_PX) == 2185  # sin reducir
    assert claude_image_tokens(6623, 4678) == 5000  # reducida a 3,75 MP
    assert image_tokens("gemini", [(10, 10), (TILE_PX, TILE_PX)]) == 2 * GEMINI_DETAILED_TOKENS
    assert image_tokens("claude", [(TILE_PX, TILE_PX)] * 2) == 2 * 2185
