"""Carpeta de una sede en DATA_DIR/procesado/ (D§3, "sedes.carpeta").

Único lugar que arma la ruta de la carpeta de una sede. La carpeta la genera el
backend, nunca el usuario; aun así, aquí se comprueba que la ruta no salga de
DATA_DIR/procesado/.
"""

from pathlib import Path

PROCESSED_DIR = "procesado"


class SiteFolderError(ValueError):
    """La carpeta de la sede no es válida."""


def processed_root(data_dir: Path) -> Path:
    """Carpeta que contiene las carpetas de todas las sedes."""
    return (data_dir / PROCESSED_DIR).resolve()


def site_folder(data_dir: Path, carpeta: str) -> Path:
    """Ruta de DATA_DIR/procesado/<carpeta>.

    Falla si el nombre está vacío, es una ruta absoluta o, ya resuelta, queda
    fuera de DATA_DIR/procesado/ (por ejemplo con "../").
    """
    if not carpeta or not carpeta.strip():
        raise SiteFolderError("La carpeta de la sede está vacía.")
    if Path(carpeta).is_absolute() or Path(carpeta).drive:
        raise SiteFolderError("La carpeta de la sede no puede ser una ruta completa.")
    root = processed_root(data_dir)
    path = (root / carpeta).resolve()
    if path == root or not path.is_relative_to(root):
        raise SiteFolderError("La carpeta de la sede queda fuera de los datos procesados.")
    return path
