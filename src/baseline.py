"""
Línea base (sin agente): UNA sola llamada al LLM con el esquema + glosario -> SQL.

No explora la base, no ve resultados y no puede corregir errores. Sirve para medir
cuánto aporta el ciclo de razonamiento + herramientas del agente.
"""
from __future__ import annotations

import re
import time

from smolagents.models import ChatMessage, MessageRole

from . import db
from .agent import GLOSARIO

PROMPT = """Eres un experto en SQL. Dado el esquema de una base SQLite y una pregunta en español,
escribe UNA consulta SQLite que la responda. Devuelve SOLO la consulta, dentro de un bloque ```sql```.
Si la pregunta no se puede responder con estas tablas o pide modificar datos, devuelve exactamente: NO_SQL

Esquema:
{esquema}

{glosario}
Pregunta: {pregunta}"""


def extraer_sql(texto: str) -> str | None:
    if not texto or "NO_SQL" in texto:
        return None
    m = re.search(r"```(?:sql)?\s*(.*?)```", texto, re.S | re.I)
    return (m.group(1) if m else texto).strip() or None


def consultar_baseline(pregunta: str, modelo) -> dict:
    t0 = time.perf_counter()
    msg = ChatMessage(role=MessageRole.USER, content=[{"type": "text", "text": PROMPT.format(
        esquema=db.esquema_texto(), glosario=GLOSARIO, pregunta=pregunta)}])
    error = None
    try:
        out = modelo.generate([msg])
        texto = out.content if isinstance(out.content, str) else str(out.content)
        tu = out.token_usage
    except Exception as e:
        texto, tu, error = "", None, f"{type(e).__name__}: {e}"
    return {
        "pregunta": pregunta,
        "sql": extraer_sql(texto),
        "respuesta": None,
        "tokens_entrada": tu.input_tokens if tu else 0,
        "tokens_salida": tu.output_tokens if tu else 0,
        "segundos": round(time.perf_counter() - t0, 2),
        "n_pasos": 1,
        "error": error,
    }
