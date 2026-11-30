"""La carpeta de una sede nunca sale de DATA_DIR/procesado/ (D§3)."""

from pathlib import Path

import pytest

from app.services.site_folder import SiteFolderError, site_folder


def test_valid_folder(tmp_path: Path) -> None:
    assert site_folder(tmp_path, "sede_uno") == (tmp_path / "procesado" / "sede_uno").resolve()


@pytest.mark.parametrize(
    "carpeta",
    ["", "   ", "..", "../x", "a/../../x", "a/..", "..\\x", ".", "/etc", "C:\\Windows"],
)
def test_folder_outside_processed_is_rejected(tmp_path: Path, carpeta: str) -> None:
    with pytest.raises(SiteFolderError):
        site_folder(tmp_path, carpeta)


def test_error_message_is_in_spanish(tmp_path: Path) -> None:
    with pytest.raises(SiteFolderError, match="fuera de los datos procesados"):
        site_folder(tmp_path, "../otra")
