"""Carpeta de una sede en DATA_DIR/procesado/ (D§3, "sedes.carpeta").

Único lugar que arma la ruta de la carpeta de una sede. La carpeta la genera el
backend, nunca el usuario; aun así, aquí se comprueba que la ruta no salga de
DATA_DIR/procesado/.
"""

from pathlib import Path

PROCESSED_DIR = "procesado"
RAW_DIR = "crudo"


class SiteFolderError(ValueError):
    """La carpeta de la sede no es válida."""


def processed_root(data_dir: Path) -> Path:
    """Carpeta que contiene las carpetas de todas las sedes."""
    return (data_dir / PROCESSED_DIR).resolve()


def _inside(root: Path, carpeta: str, where: str) -> Path:
    if not carpeta or not carpeta.strip():
        raise SiteFolderError("La carpeta de la sede está vacía.")
    if Path(carpeta).is_absolute() or Path(carpeta).drive:
        raise SiteFolderError("La carpeta de la sede no puede ser una ruta completa.")
    path = (root / carpeta).resolve()
    if path == root or not path.is_relative_to(root):
        raise SiteFolderError(f"La carpeta de la sede queda fuera de los datos {where}.")
    return path


def site_folder(data_dir: Path, carpeta: str) -> Path:
    """Ruta de DATA_DIR/procesado/<carpeta>.

    Falla si el nombre está vacío, es una ruta absoluta o, ya resuelta, queda
    fuera de DATA_DIR/procesado/ (por ejemplo con "../").
    """
    return _inside(processed_root(data_dir), carpeta, "procesados")


def raw_folder(data_dir: Path, carpeta: str) -> Path:
    """Ruta de DATA_DIR/crudo/<carpeta>: los archivos originales que subió el
    gerente (B15). Mismas reglas que `site_folder`."""
    return _inside((data_dir / RAW_DIR).resolve(), carpeta, "crudos")
