"""
Configuración del LLM. Lee las variables del archivo `.env` (ver `.env.example`).

PROVEEDOR=azure_openai   -> despliegue de Azure OpenAI en Azure AI Foundry (recomendado)
PROVEEDOR=openai_compat  -> cualquier endpoint compatible con OpenAI (p. ej. un modelo abierto
                            desplegado en Foundry: Llama, Mistral, Phi, DeepSeek...; o la API de OpenAI)
"""
from __future__ import annotations

import os

from dotenv import load_dotenv

load_dotenv()


def _f(nombre: str, defecto: str) -> float:
    return float(os.getenv(nombre, defecto))


# Precio en USD por millón de tokens (para estimar el costo de la evaluación).
# Valores por defecto: GPT-4.1-mini, despliegue Global Standard. Ajústalos si usas otro modelo.
PRECIO_ENTRADA = _f("PRECIO_ENTRADA_USD_1M", "0.40")
PRECIO_SALIDA = _f("PRECIO_SALIDA_USD_1M", "1.60")


def nombre_modelo() -> str:
    return os.getenv("AZURE_OPENAI_DEPLOYMENT") or os.getenv("MODELO", "desconocido")


def crear_modelo():
    """Devuelve un modelo de smolagents listo para usar."""
    proveedor = os.getenv("PROVEEDOR", "azure_openai")
    extra = {}
    if os.getenv("TEMPERATURA", "0") != "":
        extra["temperature"] = float(os.getenv("TEMPERATURA", "0"))

    if proveedor == "azure_openai":
        from smolagents import AzureOpenAIServerModel

        faltan = [v for v in ("AZURE_OPENAI_ENDPOINT", "AZURE_OPENAI_API_KEY", "AZURE_OPENAI_DEPLOYMENT")
                  if not os.getenv(v)]
        if faltan:
            raise RuntimeError(f"Faltan variables en .env: {', '.join(faltan)}")
        return AzureOpenAIServerModel(
            model_id=os.environ["AZURE_OPENAI_DEPLOYMENT"],  # nombre del DESPLIEGUE, no del modelo
            azure_endpoint=os.environ["AZURE_OPENAI_ENDPOINT"],
            api_key=os.environ["AZURE_OPENAI_API_KEY"],
            api_version=os.getenv("AZURE_OPENAI_API_VERSION", "2024-10-21"),
            **extra,
        )
    if proveedor == "openai_compat":
        from smolagents import OpenAIServerModel

        return OpenAIServerModel(
            model_id=os.environ["MODELO"],
            api_base=os.getenv("API_BASE"),  # None => api.openai.com
            api_key=os.environ["API_KEY"],
            **extra,
        )
    raise ValueError(f"PROVEEDOR desconocido: {proveedor}")


if __name__ == "__main__":  # python -m src.config  -> prueba rápida de la conexión
    from smolagents.models import ChatMessage, MessageRole

    m = crear_modelo()
    r = m.generate([ChatMessage(role=MessageRole.USER, content=[{"type": "text", "text": "Responde solo: hola"}])])
    print(f"Modelo {nombre_modelo()} respondió: {r.content!r}  | tokens: {r.token_usage}")
