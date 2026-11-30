"""
Acceso SEGURO a la base de datos.

Defensa en profundidad (no confiamos en que el LLM "se porte bien"):
  1. La conexión se abre en modo solo-lectura (URI `mode=ro`) + PRAGMA query_only.
  2. Validación sintáctica: una sola sentencia, debe empezar por SELECT o WITH,
     y se rechazan palabras clave de escritura/administración.
  3. Límite de filas devueltas y límite de tiempo de ejecución.
"""
from __future__ import annotations

import os
import re
import sqlite3
import time
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = Path(os.getenv("DB_PATH", ROOT / "data" / "tienda.db"))
MAX_FILAS = int(os.getenv("MAX_FILAS", "1000"))
TIMEOUT_S = float(os.getenv("SQL_TIMEOUT_S", "10"))

PROHIBIDAS = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|TRUNCATE|ATTACH|DETACH|PRAGMA|VACUUM|REINDEX|GRANT|REVOKE)\b",
    re.IGNORECASE,
)


class SQLInseguroError(ValueError):
    """La consulta fue bloqueada por las reglas de seguridad."""


def _quitar_comentarios_y_literales(sql: str) -> str:
    sql = re.sub(r"--[^\n]*", " ", sql)
    sql = re.sub(r"/\*.*?\*/", " ", sql, flags=re.S)
    return re.sub(r"'(?:[^']|'')*'", "''", sql)  # los textos entre comillas no cuentan


def validar_sql(sql: str) -> str:
    """Devuelve la consulta limpia o lanza SQLInseguroError."""
    if not sql or not sql.strip():
        raise SQLInseguroError("La consulta está vacía.")
    limpio = sql.strip().rstrip(";").strip()
    sin_lit = _quitar_comentarios_y_literales(limpio)
    if ";" in sin_lit:
        raise SQLInseguroError("Solo se permite UNA sentencia por llamada.")
    if not re.match(r"^\s*(SELECT|WITH)\b", sin_lit, re.IGNORECASE):
        raise SQLInseguroError("Solo se permiten consultas de lectura (SELECT / WITH).")
    m = PROHIBIDAS.search(sin_lit)
    if m:
        raise SQLInseguroError(f"Palabra clave no permitida: {m.group(1).upper()}.")
    return limpio


def conectar(db_path: Path | str = DB_PATH) -> sqlite3.Connection:
    p = Path(db_path)
    if not p.exists():
        raise FileNotFoundError(f"No existe {p}. Ejecuta primero: python data/build_db.py")
    con = sqlite3.connect(f"file:{p.as_posix()}?mode=ro", uri=True, check_same_thread=False)
    con.execute("PRAGMA query_only = ON")
    return con


def ejecutar(sql: str, max_filas: int = MAX_FILAS, db_path: Path | str = DB_PATH,
             validar: bool = True) -> pd.DataFrame:
    """Ejecuta una consulta de lectura y devuelve un DataFrame (máx. `max_filas`)."""
    if validar:
        sql = validar_sql(sql)
    con = conectar(db_path)
    inicio = time.monotonic()
    # el handler se llama cada N instrucciones de la VM de SQLite; devolver 1 aborta
    con.set_progress_handler(lambda: 1 if time.monotonic() - inicio > TIMEOUT_S else 0, 10_000)
    try:
        cur = con.execute(sql)
        cols = [c[0] for c in cur.description] if cur.description else []
        filas = cur.fetchmany(max_filas + 1)
    except sqlite3.OperationalError as e:
        if "interrupted" in str(e):
            raise TimeoutError(f"La consulta superó {TIMEOUT_S:.0f} s y fue cancelada.") from e
        raise
    finally:
        con.close()
    df = pd.DataFrame(filas[:max_filas], columns=cols)
    df.attrs["truncado"] = len(filas) > max_filas
    return df


def esquema(db_path: Path | str = DB_PATH) -> dict[str, dict]:
    """Estructura de todas las tablas: columnas, tipos, llaves foráneas y nº de filas."""
    con = conectar(db_path)
    try:
        tablas = [r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        out = {}
        for t in tablas:
            cols = [(r[1], r[2], bool(r[5])) for r in con.execute(f'PRAGMA table_info("{t}")')]
            fks = [(r[3], r[2], r[4]) for r in con.execute(f'PRAGMA foreign_key_list("{t}")')]
            n = con.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]
            sql_create = con.execute("SELECT sql FROM sqlite_master WHERE name=?", (t,)).fetchone()[0]
            out[t] = {"columnas": cols, "fks": fks, "filas": n, "ddl": sql_create}
        return out
    finally:
        con.close()


def esquema_texto(db_path: Path | str = DB_PATH) -> str:
    """Esquema como DDL comentado (lo usan la herramienta y el baseline)."""
    partes = []
    for t, info in esquema(db_path).items():
        partes.append(f"-- {t}: {info['filas']} filas\n{info['ddl']};")
    return "\n\n".join(partes)
