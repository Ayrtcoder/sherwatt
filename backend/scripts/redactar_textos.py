"""Genera o promueve los textos de una sede desde sus datos procesados."""

import argparse
import logging
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile

from app.config import Settings, get_settings
from app.services.agents.advisor import Candidate, advise_site, read_candidate
from app.services.agents.advisor_context import VisibleNames
from app.services.agents.clarity_reviewer import TextError
from app.services.agents.llm import LLMError, get_llm_client
from app.services.areas import load_areas
from app.services.demo_loader import load_context
from app.services.detectors import run_all
from app.services.site_folder import site_folder

logger = logging.getLogger(__name__)


def write_candidate(path: Path, candidate: Candidate) -> None:
    """Publica un documento completo, incluso si se interrumpe la escritura."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
    try:
        temp.write_text(candidate.model_dump_json(indent=2), encoding="utf-8")
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def main(argv: list[str] | None = None, settings: Settings | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sede", required=True)
    parser.add_argument("--reemplazar", action="store_true", help="promueve el candidato sin IA")
    parser.add_argument(
        "--proveedor", choices=["gemini", "claude"], help="por defecto, LLM_PROVIDER"
    )
    parser.add_argument("--modelo", help="por defecto, LLM_MODEL o el del proveedor")
    args = parser.parse_args(argv)
    settings = settings or get_settings()
    try:
        source = site_folder(settings.data_dir, args.sede)
        if Path(args.sede).name != args.sede:
            raise TextError("Usa el nombre de la carpeta de la sede.")
        path = settings.data_dir / "crudo" / "asesor" / args.sede / "textos.json"
        _, context = load_context(source, settings.tipo_cambio)
        findings = run_all(context)
        names = VisibleNames.from_site(context.plan, load_areas(source))
        if args.reemplazar:
            candidate, _ = read_candidate(path, findings, names)
            write_candidate(source / "textos.json", candidate)
        else:
            client = get_llm_client(settings, provider=args.proveedor, model=args.modelo)
            candidate = advise_site(findings, client, names)
            write_candidate(path, candidate)
            if not candidate.aprobado:
                logger.error("Candidato sin aprobar. Revisa los motivos en %s.", path)
                return 1
    except (ValueError, OSError, LLMError) as error:
        logger.error("%s", error)
        return 1
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    sys.exit(main())
