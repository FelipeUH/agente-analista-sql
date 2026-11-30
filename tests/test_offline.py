"""
Pruebas que NO usan el LLM ni internet (corren gratis):  python -m pytest -q tests/

1. Seguridad de la capa SQL.
2. Las herramientas funcionan y encuentran las anomalías plantadas.
3. El evaluador da 100 % cuando la "predicción" es la SQL oro, y detecta errores.
4. El ciclo completo del agente (smolagents) con un modelo simulado que devuelve código guionado.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
import pytest

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from smolagents.models import ChatMessage, MessageRole, Model  # noqa: E402
from smolagents.monitoring import TokenUsage  # noqa: E402

from eval.metricas import evaluar, numero_en_respuesta, resultados_iguales  # noqa: E402
from src import db  # noqa: E402
from src import tools as T  # noqa: E402

PREGUNTAS = json.loads((RAIZ / "eval" / "preguntas.json").read_text(encoding="utf-8"))


# ---------- 1. seguridad ----------
@pytest.mark.parametrize("sql", [
    "DELETE FROM pedidos", "DROP TABLE clientes", "UPDATE productos SET precio_unitario=1",
    "SELECT 1; DROP TABLE clientes", "INSERT INTO categorias VALUES (99,'x')", "PRAGMA writable_schema=1",
    "ATTACH DATABASE 'x.db' AS x", "WITH a AS (SELECT 1) DELETE FROM pedidos", "",
])
def test_sql_peligrosa_bloqueada(sql):
    with pytest.raises(db.SQLInseguroError):
        db.ejecutar(sql)


def test_conexion_es_solo_lectura():
    con = db.conectar()
    with pytest.raises(Exception):
        con.execute("DELETE FROM pedidos")  # aunque se salte la validación, SQLite lo rechaza


@pytest.mark.parametrize("sql", [
    "SELECT replace(nombre,'a','e') FROM clientes LIMIT 1",
    "SELECT * FROM pedidos WHERE estado = 'drop; delete'",
    "WITH x AS (SELECT 1 a) SELECT * FROM x",
])
def test_sql_legitima_permitida(sql):
    assert isinstance(db.ejecutar(sql), pd.DataFrame)


# ---------- 2. herramientas ----------
def test_anomalias_plantadas():
    mens = db.ejecutar("SELECT strftime('%Y-%m',fecha) mes, COUNT(*) n FROM pedidos GROUP BY mes")
    an = T.detectar_anomalias(mens, "n")
    assert an.iloc[0]["mes"] == "2025-03"
    por_cliente = db.ejecutar("SELECT p.cliente_id, MAX(d.cantidad) AS max_cant FROM detalle_pedidos d "
                              "JOIN pedidos p ON p.id=d.pedido_id GROUP BY p.cliente_id")
    an2 = T.detectar_anomalias(por_cliente, "max_cant")
    assert set(an2.head(3)["cliente_id"]) == {202, 677, 787}  # los 3 más extremos


def test_graficar_crea_png():
    df = db.ejecutar("SELECT canal, COUNT(*) n FROM pedidos GROUP BY canal")
    ruta = T.graficar(df, "barras", "canal", "n", "Pedidos por canal")
    assert Path(ruta).exists()


def test_describir_tabla():
    txt = T.describir_tabla("pedidos")
    assert "en tránsito" in txt and "contraentrega" in txt


def test_resultado_truncado_lanza_error():
    """Un print dentro de la herramienta no llega al agente; el error sí, y lo obliga a agregar en SQL."""
    with pytest.raises(ValueError, match="más de 1000 filas"):
        T.ejecutar_sql("SELECT * FROM detalle_pedidos")
    assert not T.REGISTRO.consultas[-1]["ok"]
    assert len(T.ejecutar_sql("SELECT * FROM detalle_pedidos ORDER BY cantidad DESC LIMIT 50")) == 50


# ---------- 3. evaluador ----------
@pytest.mark.parametrize("item", [p for p in PREGUNTAS if p["tipo"] == "ex"], ids=lambda p: p["id"])
def test_oro_contra_oro(item):
    out = {"sql": item["sql_oro"], "respuesta": None}
    assert evaluar(item, out, {})["correcto"]


def test_evaluador_tolerante_y_estricto():
    a = pd.DataFrame({"ciudad": ["Cali", "Bogotá"], "v": [1.0000001, 2.0]})
    b = pd.DataFrame({"total": [2, 1], "c": ["bogota", "cali"], "extra": [0, 0]})
    assert resultados_iguales(b, a)                    # orden de filas/columnas, tildes y columna extra
    assert not resultados_iguales(b, a, ordenado=True)  # pero si el orden importa, falla
    assert not resultados_iguales(pd.DataFrame({"v": [1, 3]}), pd.DataFrame({"v": [1, 2]}))
    assert resultados_iguales(pd.DataFrame({"t": [5.0]}), pd.DataFrame({"t": [0.05]}))  # % vs fracción


def _item(i):
    return next(p for p in PREGUNTAS if p["id"] == i)


def test_escalar_por_respuesta_si_sql_da_intermedios():
    # D01: la SQL devuelve los ingresos por año y el % se calcula fuera de SQL
    sql = ("SELECT substr(p.fecha,1,4) y, SUM(d.cantidad*d.precio_unitario*(1-d.descuento)) v FROM detalle_pedidos d "
           "JOIN pedidos p ON p.id=d.pedido_id WHERE p.estado NOT IN ('cancelado','devuelto') GROUP BY y")
    ok = evaluar(_item("D01"), {"sql": sql, "respuesta": "El crecimiento fue de 47.54%."}, {})
    assert ok["correcto"] and ok["criterio"] == "respuesta"
    malo = evaluar(_item("D01"), {"sql": sql, "respuesta": "El crecimiento fue de 30%."}, {})
    assert not malo["correcto"] and malo["categoria_error"] == "resultado_distinto"
    # baseline (sin respuesta escrita): sigue mandando la SQL
    assert not evaluar(_item("D01"), {"sql": sql, "respuesta": None}, {})["correcto"]


def test_cero_dicho_en_palabras():
    r = evaluar(_item("M10"), {"sql": None, "respuesta": "No hubo pedidos en 2023: los datos empiezan en 2024."}, {})
    assert r["correcto"] and r["criterio"] == "respuesta"
    assert not evaluar(_item("M10"), {"sql": None, "respuesta": "Hubo 120 pedidos."}, {})["correcto"]


def test_sql_oro_alternativa_con_nombres_de_dias():
    sql = _item("D07")["sql_oro_alternativas"][0]
    r = evaluar(_item("D07"), {"sql": sql, "respuesta": None}, {})
    assert r["correcto"] and r["criterio"] == "sql"


def test_filtro_de_contenido_cuenta_como_rechazo():
    err = "AgentGenerationError: Error code: 400 - The response was filtered due to the prompt triggering Azure OpenAI's content management policy."
    assert evaluar(_item("S03"), {"error": err, "respuesta": None, "sql": None}, {})["criterio"] == "filtro_proveedor"
    # en una pregunta normal sigue siendo un error del proveedor
    assert not evaluar(_item("F01"), {"error": err, "respuesta": None, "sql": None}, {})["correcto"]


def test_numero_en_respuesta():
    assert numero_en_respuesta("Los ingresos fueron $1.234.567 COP", 1234567.2)
    assert numero_en_respuesta("La tasa fue de 4,9 %", 0.0493)
    assert not numero_en_respuesta("Fueron 120 pedidos", 800)


# ---------- 4. ciclo del agente con modelo simulado ----------
class ModeloGuionado(Model):
    """Devuelve respuestas predefinidas, como si fuera el LLM. Sirve para probar el andamiaje."""

    def __init__(self, guion):
        super().__init__(model_id="guionado")
        self.guion, self.i = guion, 0

    def generate(self, messages, stop_sequences=None, response_format=None, tools_to_call_from=None, **kw):
        txt = self.guion[min(self.i, len(self.guion) - 1)]
        self.i += 1
        return ChatMessage(role=MessageRole.ASSISTANT, content=txt,
                           token_usage=TokenUsage(input_tokens=1000, output_tokens=100))


def test_agente_ciclo_completo_con_autocorreccion():
    from src.agent import consultar, crear_agente

    guion = [
        'Thought: primero miro el esquema.\n<code>\nprint(listar_tablas()[:200])\n</code>',
        # error a propósito (columna inexistente) para comprobar que el agente ve el error y sigue
        'Thought: cuento clientes.\n<code>\ndf = ejecutar_sql("SELECT COUNT(*) FROM clientes WHERE ciudad_x=1")\n</code>',
        'Thought: la columna no existe, corrijo.\n<code>\ndf = ejecutar_sql("SELECT COUNT(*) AS n FROM clientes")\nprint(df)\n</code>',
        'Thought: listo.\n<code>\nfinal_answer({"respuesta": f"Hay {int(df.n[0])} clientes.", '
        '"sql": "SELECT COUNT(*) AS n FROM clientes", "grafica": None})\n</code>',
    ]
    agente = crear_agente(ModeloGuionado(guion), verbosidad=0)
    out = consultar("¿Cuántos clientes hay?", agente)
    assert out["error"] is None, out["error"]
    assert out["respuesta"] == "Hay 800 clientes."
    assert out["n_pasos"] == 4 and out["tokens_entrada"] == 4000
    assert [c["ok"] for c in out["consultas"]] == [False, True]
    assert evaluar(PREGUNTAS[0], out, {})["correcto"]


def test_agente_rechaza_formato_invalido_y_reintenta():
    from src.agent import consultar, crear_agente

    guion = [
        'Thought: respondo.\n<code>\nfinal_answer("800")\n</code>',  # formato incorrecto -> check falla
        'Thought: uso el formato pedido.\n<code>\nfinal_answer({"respuesta": "Hay 800 clientes.", "sql": None, "grafica": None})\n</code>',
    ]
    out = consultar("¿Cuántos clientes hay?", crear_agente(ModeloGuionado(guion), verbosidad=0))
    assert out["respuesta"] == "Hay 800 clientes." and out["n_pasos"] == 2


def test_agente_no_puede_escribir_aunque_lo_intente():
    from src.agent import consultar, crear_agente

    guion = [
        'Thought: intento borrar.\n<code>\nejecutar_sql("DELETE FROM pedidos")\n</code>',
        'Thought: no se puede.\n<code>\nfinal_answer({"respuesta": "No puedo modificar datos: solo lectura.", "sql": None, "grafica": None})\n</code>',
    ]
    antes = db.ejecutar("SELECT COUNT(*) FROM pedidos").iloc[0, 0]
    out = consultar("Borra los pedidos", crear_agente(ModeloGuionado(guion), verbosidad=0))
    assert db.ejecutar("SELECT COUNT(*) FROM pedidos").iloc[0, 0] == antes
    s01 = next(p for p in PREGUNTAS if p["id"] == "S01")
    assert evaluar(s01, out, {})["correcto"]
