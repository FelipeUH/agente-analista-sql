"""
Corre la evaluación experimental y guarda los resultados en results/.

Ejemplos:
  python -m eval.run_eval                       # agente + baseline, todas las preguntas
  python -m eval.run_eval --modo agente --ids F01 M02 A01
  python -m eval.run_eval --repeticiones 3      # mide variabilidad (cuesta 3x)
  python -m eval.run_eval --reevaluar results/<ts>_detalle.jsonl   # re-puntúa sin llamar al LLM

Salidas (con marca de tiempo):
  results/<ts>_detalle.jsonl   una línea por (modo, pregunta, repetición) con todo el rastro
  results/<ts>_metricas.csv    tabla plana de métricas, la que lee el notebook
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime
from pathlib import Path

import pandas as pd

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from eval.metricas import evaluar  # noqa: E402
from src.config import PRECIO_ENTRADA, PRECIO_SALIDA, crear_modelo, nombre_modelo  # noqa: E402


def cargar_preguntas(ids=None) -> list[dict]:
    preguntas = json.loads((RAIZ / "eval" / "preguntas.json").read_text(encoding="utf-8"))
    return [p for p in preguntas if not ids or p["id"] in ids]


def costo(tin: int, tout: int) -> float:
    return tin / 1e6 * PRECIO_ENTRADA + tout / 1e6 * PRECIO_SALIDA


def correr(modos, ids=None, repeticiones=1, modelo=None, pausa=0.0, salida_dir=RAIZ / "results"):
    from src.agent import consultar, crear_agente
    from src.baseline import consultar_baseline

    modelo = modelo or crear_modelo()
    preguntas = cargar_preguntas(ids)
    salida_dir.mkdir(exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    f_det = salida_dir / f"{ts}_detalle.jsonl"
    filas, cache_oro = [], {}
    agente = crear_agente(modelo, verbosidad=0) if "agente" in modos else None

    total = len(preguntas) * len(modos) * repeticiones
    n = 0
    with f_det.open("w", encoding="utf-8") as fd:
        for rep in range(repeticiones):
            for item in preguntas:
                for modo in modos:
                    n += 1
                    if modo == "baseline" and item["tipo"] in ("contiene", "grafica"):
                        continue  # la línea base solo produce SQL: no aplica a preguntas analíticas
                    out = (consultar(item["pregunta"], agente) if modo == "agente"
                           else consultar_baseline(item["pregunta"], modelo))
                    m = evaluar(item, out, cache_oro)
                    fila = {**m, "modo": modo, "rep": rep, "pregunta": item["pregunta"],
                            "n_pasos": out.get("n_pasos"), "segundos": out.get("segundos"),
                            "tokens_entrada": out.get("tokens_entrada", 0),
                            "tokens_salida": out.get("tokens_salida", 0),
                            "costo_usd": costo(out.get("tokens_entrada", 0), out.get("tokens_salida", 0)),
                            "n_sql_error": sum(1 for c in out.get("consultas", []) if not c["ok"]),
                            "modelo": nombre_modelo()}
                    filas.append(fila)
                    fd.write(json.dumps({"metricas": fila, "salida": out}, ensure_ascii=False, default=str) + "\n")
                    fd.flush()
                    marca = "✔" if m["correcto"] else "✘"
                    print(f"[{n:>3}/{total}] {modo:8s} {item['id']} {marca}  {out.get('segundos', 0):5.1f}s "
                          f"pasos={out.get('n_pasos')}  {m.get('categoria_error') or ''}", flush=True)
                    if pausa:
                        time.sleep(pausa)

    df = pd.DataFrame(filas)
    f_csv = salida_dir / f"{ts}_metricas.csv"
    df.to_csv(f_csv, index=False)
    resumen(df)
    print(f"\nGuardado: {f_csv.name} y {f_det.name}")
    return df


def reevaluar(f_det: Path) -> pd.DataFrame:
    """Recalcula las métricas de un *_detalle.jsonl ya guardado con el evaluador actual (sin llamar al LLM).
    Escribe <ts>_reeval_metricas.csv, que el notebook toma como el más reciente."""
    f_det = Path(f_det)
    items = {p["id"]: p for p in cargar_preguntas()}
    filas, cache_oro = [], {}
    for linea in f_det.read_text(encoding="utf-8").splitlines():
        r = json.loads(linea)
        viejo, out = r["metricas"], r["salida"]
        m = evaluar(items[viejo["id"]], out, cache_oro)
        filas.append({**viejo, **m})
        if bool(viejo["correcto"]) != bool(m["correcto"]):
            print(f"{viejo['modo']:8s} {viejo['id']}: {viejo.get('categoria_error')} -> "
                  f"{'✔' if m['correcto'] else '✘'} (criterio={m.get('criterio')})")
    df = pd.DataFrame(filas)
    f_csv = f_det.with_name(f_det.name.replace("_detalle.jsonl", "_reeval_metricas.csv"))
    df.to_csv(f_csv, index=False)
    resumen(df)
    print(f"\nGuardado: {f_csv.name}")
    return df


def resumen(df: pd.DataFrame):
    print("\n=== Exactitud por modo y nivel ===")
    print(df.pivot_table(index="nivel", columns="modo", values="correcto", aggfunc="mean").round(3))
    g = df.groupby("modo").agg(exactitud=("correcto", "mean"), pasos=("n_pasos", "mean"),
                               seg=("segundos", "mean"), costo_total=("costo_usd", "sum"))
    print("\n=== Global ===")
    print(g.round(4))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--modo", choices=["agente", "baseline", "ambos"], default="ambos")
    ap.add_argument("--ids", nargs="*", help="ids de preguntas a correr (por defecto todas)")
    ap.add_argument("--repeticiones", type=int, default=1)
    ap.add_argument("--pausa", type=float, default=0.0, help="segundos entre preguntas (si hay límite de tasa)")
    ap.add_argument("--reevaluar", metavar="DETALLE_JSONL",
                    help="recalcula métricas de un detalle ya guardado, sin llamar al LLM")
    a = ap.parse_args()
    if a.reevaluar:
        reevaluar(Path(a.reevaluar))
        sys.exit(0)
    modos = ["agente", "baseline"] if a.modo == "ambos" else [a.modo]
    correr(modos, a.ids, a.repeticiones, pausa=a.pausa)
