"""Prueba manual: una llamada real y corta a la IA para comprobar la clave (B6).

Uso (desde backend/):
    python -m scripts.probar_llm
    python -m scripts.probar_llm --proveedor claude
    python -m scripts.probar_llm --proveedor gemini --modelo gemini-3.8-flash

Siempre hace la misma pregunta, con salida estructurada, para comparar
proveedores y modelos. Muestra el modelo, la respuesta, los tokens y el costo
estimado. Nunca muestra la clave. Cuesta una fracción de centavo.
"""

import argparse
import logging
import sys

from pydantic import BaseModel, Field

from app.services.agents.llm import LLMError, Message, get_llm_client

logger = logging.getLogger("probar_llm")

SYSTEM = "Respondes en español y solo con los datos que se piden."
QUESTION = "¿Cuál es la capital del Perú y en qué región natural está?"


class Prueba(BaseModel):
    capital: str = Field(description="Nombre de la ciudad")
    region: str = Field(description="Costa, sierra o selva")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Llamada corta a la IA para probar la clave.")
    parser.add_argument(
        "--proveedor", choices=["gemini", "claude"], help="por defecto, LLM_PROVIDER"
    )
    parser.add_argument("--modelo", help="por defecto, LLM_MODEL o el del proveedor")
    args = parser.parse_args(argv)

    try:
        client = get_llm_client(provider=args.proveedor, model=args.modelo)
        logger.info("Proveedor: %s · modelo: %s", client.provider, client.model)
        result = client.complete(
            SYSTEM, [Message(role="user", text=QUESTION)], response_model=Prueba
        )
    except LLMError as error:
        logger.error("Error: %s", error.message)
        return 1

    usage = result.usage
    cost = "desconocido" if usage.cost_usd is None else f"USD {usage.cost_usd:.6f}"
    logger.info("Respuesta validada: %s", result.parsed.model_dump() if result.parsed else None)
    logger.info(
        "Tokens: %d de entrada, %d de salida, %d de razonamiento · %.0f ms · costo %s",
        usage.input_tokens,
        usage.output_tokens,
        usage.thinking_tokens,
        result.latency_ms,
        cost,
    )
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    # Las bibliotecas HTTP no muestran nada (ni direcciones ni cabeceras).
    for name in ("httpx", "httpx2", "httpcore", "httpcore2", "google_genai", "anthropic"):
        logging.getLogger(name).setLevel(logging.WARNING)
    logging.getLogger("app.services.agents.llm").setLevel(logging.WARNING)
    sys.exit(main())
