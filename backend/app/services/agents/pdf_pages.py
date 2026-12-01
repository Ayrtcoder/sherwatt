"""Páginas de un PDF como texto e imagen, para los lectores de IA (D§2)."""

import io
import logging
from dataclasses import dataclass

import pypdfium2 as pdfium

logger = logging.getLogger(__name__)

DEFAULT_DPI = 150
PDF_POINTS_PER_INCH = 72

MSG_BAD_PDF = "El archivo no es un PDF válido o está dañado."
MSG_EMPTY_PDF = "El PDF no tiene páginas."


@dataclass(frozen=True)
class PdfPage:
    """Una página: su texto (puede venir vacío si es escaneada) y su imagen PNG."""

    number: int  # desde 1
    text: str
    png: bytes


def pdf_pages(pdf: bytes, dpi: int = DEFAULT_DPI) -> list[PdfPage]:
    """Texto y PNG de cada página. Lanza ValueError con un mensaje en español."""
    try:
        document = pdfium.PdfDocument(pdf)
    except pdfium.PdfiumError:
        raise ValueError(MSG_BAD_PDF) from None
    try:
        if len(document) == 0:
            raise ValueError(MSG_EMPTY_PDF)
        pages: list[PdfPage] = []
        for index in range(len(document)):
            page = document[index]
            text = page.get_textpage().get_text_bounded().strip()
            image = page.render(scale=dpi / PDF_POINTS_PER_INCH).to_pil()
            buffer = io.BytesIO()
            image.save(buffer, format="PNG")
            pages.append(PdfPage(number=index + 1, text=text, png=buffer.getvalue()))
        return pages
    finally:
        document.close()
