"""
Herramientas (tools) que el agente puede invocar.

  listar_tablas       -> esquema completo de la base (DDL + nº de filas)
  describir_tabla     -> columnas, ejemplos de filas y valores posibles de columnas categóricas
  ejecutar_sql        -> ejecuta SQL de SOLO LECTURA y devuelve un pandas.DataFrame
  graficar            -> genera una gráfica PNG a partir de un DataFrame
  detectar_anomalias  -> marca valores atípicos de una serie (z-score robusto o IQR)

Cada llamada queda registrada en `REGISTRO` para poder auditar y evaluar al agente.
"""
from __future__ import annotations

import re
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from smolagents import tool  # noqa: E402

from . import db  # noqa: E402

OUT_DIR = db.ROOT / "outputs"
OUT_DIR.mkdir(exist_ok=True)


@dataclass
class Registro:
    """Bitácora de lo que hizo el agente en la ejecución actual."""
    consultas: list[dict] = field(default_factory=list)   # {sql, ok, error, filas, seg}
    graficas: list[str] = field(default_factory=list)
    resultados: dict[str, Any] = field(default_factory=dict)  # sql -> DataFrame (para no re-ejecutar en la UI)

    def reiniciar(self):
        self.consultas.clear()
        self.graficas.clear()
        self.resultados.clear()

    @property
    def ultima_sql_ok(self) -> str | None:
        for c in reversed(self.consultas):
            if c["ok"]:
                return c["sql"]
        return None


REGISTRO = Registro()


@tool
def listar_tablas() -> str:
    """Devuelve el esquema completo de la base de datos de la tienda: el CREATE TABLE de cada
    tabla (columnas, tipos, comentarios con el significado y unidades) y su número de filas.
    Úsala SIEMPRE al empezar, antes de escribir cualquier SQL.
    """
    return db.esquema_texto()


@tool
def describir_tabla(tabla: str) -> str:
    """Describe una tabla en detalle: 3 filas de ejemplo, valores distintos de las columnas de texto
    con pocas categorías (útil para saber cómo se escriben, p. ej. 'entregado' o 'en tránsito'),
    y mínimo/máximo de columnas numéricas y de fecha.

    Args:
        tabla: nombre exacto de la tabla (por ejemplo 'pedidos').
    """
    info = db.esquema()
    if tabla not in info:
        return f"La tabla '{tabla}' no existe. Tablas disponibles: {', '.join(info)}"
    lineas = [f"Tabla {tabla} ({info[tabla]['filas']} filas)"]
    ejemplo = db.ejecutar(f'SELECT * FROM "{tabla}" LIMIT 3', validar=False)
    lineas.append("Ejemplo de filas:\n" + ejemplo.to_string(index=False))
    for nombre, tipo, _pk in info[tabla]["columnas"]:
        q = f'SELECT COUNT(DISTINCT "{nombre}") n, MIN("{nombre}") mn, MAX("{nombre}") mx FROM "{tabla}"'
        n, mn, mx = db.ejecutar(q, validar=False).iloc[0]
        if tipo.upper() == "TEXT" and n <= 20:
            vals = db.ejecutar(f'SELECT DISTINCT "{nombre}" FROM "{tabla}" ORDER BY 1', validar=False)
            lineas.append(f"- {nombre}: valores posibles = {vals.iloc[:, 0].tolist()}")
        else:
            lineas.append(f"- {nombre} ({tipo}): {n} valores distintos, mín={mn}, máx={mx}")
    return "\n".join(lineas)


@tool
def ejecutar_sql(consulta: str) -> Any:
    """Ejecuta UNA consulta SQL de solo lectura (SELECT o WITH) en SQLite y devuelve un
    pandas.DataFrame con el resultado (máximo 1000 filas: si la consulta devuelve más, se lanza un
    error y debes agregar o filtrar dentro del SQL). Las consultas de escritura
    (INSERT, UPDATE, DELETE, DROP, ...) son bloqueadas. Si hay un error, se lanza una excepción
    con el mensaje de SQLite: léelo, corrige la consulta y vuelve a intentarlo.
    Recuerda: es SQLite (usa strftime('%Y-%m', fecha) para agrupar por mes, no DATE_TRUNC).

    Args:
        consulta: la sentencia SQL a ejecutar.
    """
    t0 = time.perf_counter()
    try:
        df = db.ejecutar(consulta)
    except Exception as e:  # se registra y se re-lanza para que el agente lo vea y se corrija
        REGISTRO.consultas.append({"sql": consulta, "ok": False, "error": str(e), "filas": 0,
                                   "seg": time.perf_counter() - t0})
        raise
    if df.attrs.get("truncado"):
        # Se lanza un error (y no un print): lo que imprime una herramienta no llega a la observación
        # del agente en smolagents, pero las excepciones sí, y así el agente rehace la consulta.
        msg = (f"El resultado tiene más de {len(df)} filas y se truncaría: el análisis quedaría incompleto. "
               "Rehaz la consulta agregando, filtrando u ordenando dentro del SQL "
               "(GROUP BY, WHERE, ORDER BY ... LIMIT).")
        REGISTRO.consultas.append({"sql": consulta, "ok": False, "error": msg, "filas": len(df),
                                   "seg": time.perf_counter() - t0})
        raise ValueError(msg)
    REGISTRO.consultas.append({"sql": consulta, "ok": True, "error": None, "filas": len(df),
                               "seg": time.perf_counter() - t0})
    REGISTRO.resultados[consulta.strip()] = df
    return df


@tool
def graficar(datos: Any, tipo: str, x: str, y: str, titulo: str, serie: str = None) -> str:
    """Crea una gráfica PNG a partir de un DataFrame y devuelve la ruta del archivo.

    Args:
        datos: pandas.DataFrame con los datos ya agregados (por ejemplo el resultado de ejecutar_sql).
        tipo: 'linea', 'barras', 'barras_h' (barras horizontales), 'dispersion' o 'torta'.
        x: nombre de la columna para el eje X (o las etiquetas en 'torta').
        y: nombre de la columna numérica para el eje Y (o los valores en 'torta').
        titulo: título de la gráfica, en español.
        serie: opcional, columna categórica para dibujar una línea/barra por cada valor (p. ej. 'canal').
    """
    if not isinstance(datos, pd.DataFrame):
        datos = pd.DataFrame(datos)
    for c in [x, y] + ([serie] if serie else []):
        if c not in datos.columns:
            raise ValueError(f"La columna '{c}' no está en los datos. Columnas: {list(datos.columns)}")
    fig, ax = plt.subplots(figsize=(9, 4.8), dpi=110)
    tipo = tipo.lower().strip()
    if serie:
        tabla = datos.pivot_table(index=x, columns=serie, values=y, aggfunc="sum").sort_index()
        if tipo in ("barras", "barras_h"):
            tabla.plot(kind="bar" if tipo == "barras" else "barh", ax=ax)
        else:
            tabla.plot(ax=ax, marker="o", ms=3)
    elif tipo == "linea":
        ax.plot(datos[x].astype(str), datos[y], marker="o", ms=3)
    elif tipo == "barras":
        ax.bar(datos[x].astype(str), datos[y])
    elif tipo == "barras_h":
        ax.barh(datos[x].astype(str), datos[y])
        ax.invert_yaxis()
    elif tipo == "dispersion":
        ax.scatter(datos[x], datos[y], s=14, alpha=0.7)
    elif tipo == "torta":
        ax.pie(datos[y], labels=datos[x].astype(str), autopct="%1.1f%%")
    else:
        raise ValueError("tipo debe ser: linea, barras, barras_h, dispersion o torta")
    ax.set_title(titulo)
    if tipo != "torta":
        ax.set_xlabel(x)
        ax.set_ylabel(y)
        ax.grid(alpha=0.3)
        ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:,.0f}".replace(",", ".")))
        if len(datos) > 8 and tipo in ("linea", "barras") or serie:
            plt.setp(ax.get_xticklabels(), rotation=45, ha="right")
    fig.tight_layout()
    nombre = re.sub(r"[^a-z0-9]+", "_", titulo.lower())[:40].strip("_") or "grafica"
    ruta = OUT_DIR / f"{nombre}_{uuid.uuid4().hex[:6]}.png"
    fig.savefig(ruta)
    plt.close(fig)
    REGISTRO.graficas.append(str(ruta))
    return str(ruta)


@tool
def detectar_anomalias(datos: Any, columna_valor: str, metodo: str = "robusto", umbral: float = 3.5) -> Any:
    """Detecta valores atípicos en una columna numérica de un DataFrame y devuelve SOLO las filas
    anómalas, con dos columnas nuevas: 'puntaje' (qué tan lejos está de lo normal) y 'direccion'
    ('alto' o 'bajo'). Imprime además un resumen estadístico.
    Úsala sobre datos agregados (p. ej. pedidos por día o ventas por mes), no sobre la tabla cruda.

    Args:
        datos: pandas.DataFrame con la serie a analizar.
        columna_valor: columna numérica a evaluar.
        metodo: 'robusto' (z-score con mediana y MAD, recomendado) o 'iqr' (rango intercuartílico).
        umbral: sensibilidad. Robusto: 3.5 por defecto (más bajo = más anomalías). IQR: usa 1.5.
    """
    if not isinstance(datos, pd.DataFrame):
        datos = pd.DataFrame(datos)
    v = pd.to_numeric(datos[columna_valor], errors="coerce").astype(float)
    df = datos.copy()
    if metodo == "iqr":
        q1, q3 = np.nanpercentile(v, [25, 75])
        iqr = q3 - q1 or 1e-9
        punt = np.where(v > q3, (v - q3) / iqr, np.where(v < q1, (q1 - v) / iqr, 0.0))
        marca = punt > umbral
    else:
        med = np.nanmedian(v)
        mad = np.nanmedian(np.abs(v - med))
        if mad > 0:
            punt = 0.6745 * (v - med) / mad
        else:  # más de la mitad de los valores son iguales: usar la desviación media absoluta
            meanad = np.nanmean(np.abs(v - med)) or 1e-9
            punt = (v - med) / (1.253314 * meanad)
        marca = np.abs(punt) > umbral
        punt = np.abs(punt)
    df["puntaje"] = np.round(punt, 2)
    df["direccion"] = np.where(v >= np.nanmedian(v), "alto", "bajo")
    anom = df[marca].sort_values("puntaje", ascending=False)
    print(f"Resumen de '{columna_valor}': n={v.notna().sum()}, mediana={np.nanmedian(v):,.2f}, "
          f"media={np.nanmean(v):,.2f}, desv={np.nanstd(v):,.2f}. "
          f"Método={metodo}, umbral={umbral}: {len(anom)} anomalías.")
    return anom


TODAS = [listar_tablas, describir_tabla, ejecutar_sql, graficar, detectar_anomalias]
