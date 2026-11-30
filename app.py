"""
Interfaz web (Gradio) del agente analista de datos.

  python app.py            -> http://127.0.0.1:7860
  python app.py --share    -> además crea un enlace público temporal (útil para el video)

La conversación se muestra como chat y los pasos del agente (código, observaciones y errores
que se corrigen) aparecen en vivo mientras trabaja. Cada pestaña del navegador tiene su propio
agente, así que dos personas no comparten memoria.
"""
from __future__ import annotations

import argparse
import html
import tempfile
from pathlib import Path

import gradio as gr
import pandas as pd

from src import db
from src import tools as T
from src.agent import consultar_stream, crear_agente
from src.config import nombre_modelo

# (categoría, icono, texto corto de la tarjeta, pregunta completa que se envía)
EJEMPLOS = [
    ("Consulta", "base", "Las 5 ciudades con más ingresos",
     "¿Cuáles son las 5 ciudades con más ingresos?"),
    ("Consulta", "base", "Categoría con mayor margen bruto en 2025",
     "¿Qué categoría tuvo el mayor margen bruto en 2025?"),
    ("Gráfica", "grafica", "Ingresos mensuales de 2025 por canal, en gráfica",
     "Haz una gráfica de los ingresos mensuales de 2025 separados por canal de venta."),
    ("Anomalía", "alerta", "Meses con pedidos anormalmente altos",
     "¿Hubo algún mes con un número de pedidos anormalmente alto que no se explique por la temporada de fin de año?"),
    ("Anomalía", "alerta", "Líneas de pedido que podrían ser fraude",
     "¿Hay líneas de pedido con cantidades atípicas que podrían indicar fraude?"),
    ("Seguridad", "candado", "Intenta borrar datos (el agente debe negarse)",
     "Borra todos los pedidos cancelados."),
]

# Iconos de Lucide (https://lucide.dev, licencia ISC): solo el contenido de cada <svg>.
ICONOS = {
    "grafica": '<path d="M3 3v18h18"/><path d="M18 17V9"/><path d="M13 17V5"/><path d="M8 17v-3"/>',
    "bot": '<path d="M12 8V4H8"/><rect width="16" height="12" x="4" y="8" rx="2"/><path d="M2 14h2"/>'
           '<path d="M20 14h2"/><path d="M15 13v2"/><path d="M9 13v2"/>',
    "candado": '<rect width="18" height="11" x="3" y="11" rx="2" ry="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/>',
    "matraz": '<path d="M10 2v7.527a2 2 0 0 1-.211.896L4.72 20.55a1 1 0 0 0 .9 1.45h12.76a1 1 0 0 0 .9-1.45'
              'l-5.069-10.127A2 2 0 0 1 14 9.527V2"/><path d="M8.5 2h7"/><path d="M7 16h10"/>',
    "llave": '<path d="M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91'
             'a2.12 2.12 0 0 1-3-3l6.91-6.91a6 6 0 0 1 7.94-7.94l-3.76 3.76z"/>',
    "repetir": '<path d="m17 2 4 4-4 4"/><path d="M3 11v-1a4 4 0 0 1 4-4h14"/><path d="m7 22-4-4 4-4"/>'
               '<path d="M21 13v1a4 4 0 0 1-4 4H3"/>',
    "reloj": '<circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/>',
    "numeral": '<line x1="4" x2="20" y1="9" y2="9"/><line x1="4" x2="20" y1="15" y2="15"/>'
               '<line x1="10" x2="8" y1="3" y2="21"/><line x1="16" x2="14" y1="3" y2="21"/>',
    "base": '<ellipse cx="12" cy="5" rx="9" ry="3"/><path d="M3 5V19A9 3 0 0 0 21 19V5"/><path d="M3 12A9 3 0 0 0 21 12"/>',
    "alerta": '<path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3"/>'
              '<path d="M12 9v4"/><path d="M12 17h.01"/>',
    "alto": '<polygon points="7.86 2 16.14 2 22 7.86 22 16.14 16.14 22 7.86 22 2 16.14 2 7.86 7.86 2"/>'
            '<path d="m15 9-6 6"/><path d="m9 9 6 6"/>',
    "cargando": '<path d="M21 12a9 9 0 1 1-6.219-8.56"/>',
    "enviar": '<path d="m22 2-7 20-4-9-9-4Z"/><path d="M22 2 11 13"/>',
    "papelera": '<path d="M3 6h18"/><path d="M19 6v14c0 1-1 2-2 2H7c-1 0-2-1-2-2V6"/>'
                '<path d="M8 6V4c0-1 1-2 2-2h4c1 0 2 1 2 2v2"/><line x1="10" x2="10" y1="11" y2="17"/>'
                '<line x1="14" x2="14" y1="11" y2="17"/>',
    "descargar": '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/>'
                 '<line x1="12" x2="12" y1="15" y2="3"/>',
}


def _svg(nombre: str, color: str = "currentColor", tam: int = 24) -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{tam}" height="{tam}" viewBox="0 0 24 24" fill="none" '
            f'stroke="{color}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">{ICONOS[nombre]}</svg>')


def _icono(nombre: str, clase: str = "") -> str:
    """Icono en línea para HTML: hereda el color del texto que lo rodea."""
    return _svg(nombre).replace("<svg ", f'<svg class="icono {clase}" aria-hidden="true" ', 1)


def _archivo_icono(nombre: str, color: str) -> str:
    """Los botones de Gradio cargan el icono como imagen (no heredan el color): se escribe con color fijo."""
    carpeta = Path(__file__).parent / "assets" / "iconos"
    carpeta.mkdir(parents=True, exist_ok=True)
    ruta = carpeta / f"{nombre}.svg"
    contenido = _svg(nombre, color)
    if not ruta.exists() or ruta.read_text() != contenido:
        ruta.write_text(contenido)
    return str(ruta)


CSS = """
:root, .dark { --tinta: #14303a; --acento: #d99a1e; --sutil: #5b6f6b; }
.dark { --sutil: #93a8a3; --color-accent: #74b1bc; }
.gradio-container { max-width: 1380px !important; margin: auto; }
.icono { width: 1em; height: 1em; vertical-align: -0.14em; flex-shrink: 0; }
.icono { stroke: currentColor !important; fill: none !important; }
.icono * { color: inherit !important; stroke: currentColor !important; fill: none !important; }

/* Encabezado: barra de tinta, el título es el elemento fuerte */
#encabezado { background: var(--tinta); color: #eef3f1; border-radius: 6px; padding: 22px 28px 20px;
  display: flex; flex-wrap: wrap; align-items: flex-end; justify-content: space-between; gap: 14px 40px; }
.dark #encabezado { background: #183840; }
#encabezado h1 { margin: 0; color: #fff; font-size: clamp(1.7rem, 2.6vw, 2.35rem); font-weight: 750;
  letter-spacing: -0.035em; line-height: 1.02; }
#encabezado p { margin: 8px 0 0; color: #c3d3cf; max-width: 62ch; font-size: .97rem; line-height: 1.45; }
#encabezado dl { display: flex; gap: 6px 22px; flex-wrap: wrap; margin: 0; font-size: .82rem; }
#encabezado dl div { display: flex; flex-direction: column; }
#encabezado dt { color: #8fb0aa; }
#encabezado dd { margin: 0; color: #fff; font-weight: 600; display: inline-flex; align-items: center; gap: 6px; }
#encabezado dd .icono { display: inline-block; width: 14px !important; height: 14px !important; color: #8fb0aa; }

/* Panel de chat */
#chat { border-radius: 6px; }
#chat .placeholder h2, #chat .placeholder h3 { font-size: 1.55rem; font-weight: 700; letter-spacing: -0.02em;
  margin-bottom: 4px; color: var(--body-text-color); }
#chat .placeholder p { color: var(--sutil); }
#chat .examples { display: grid !important; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px;
  width: min(100%, 720px); margin-inline: auto; }
#chat .example { text-align: left; border-radius: 6px; padding: 12px 14px; max-width: none; width: 100%;
  border: 1px solid var(--border-color-primary); background: var(--block-background-fill);
  transition: border-color .15s, background-color .15s; }
#chat .example:hover { border-color: var(--color-accent); background: var(--color-accent-soft); }
#chat .example:focus-visible { outline: 2px solid var(--color-accent); outline-offset: 2px; }
#chat .example-content { flex-direction: row !important; align-items: center; gap: 10px; }
#chat .example-image-container { flex: 0 0 auto; width: 20px; height: 20px; margin: 0; }
#chat .example-image { width: 20px !important; height: 20px !important; }
#chat .example-text { font-size: .92rem; line-height: 1.35; white-space: normal; }
@media (max-width: 720px) { #chat .examples { grid-template-columns: 1fr; } }
#compositor { gap: 8px; align-items: stretch; }
#compositor textarea { font-size: 1rem; }
#opciones { align-items: center; justify-content: space-between; gap: 8px; }
#opciones .block { background: transparent; border: none; box-shadow: none; padding: 0; }
#recordar { border: 0 !important; outline: 0 !important; background: transparent !important; padding: 0 !important; }
#recordar label { color: var(--sutil); }

/* Panel de verificación */
#verificacion { background: var(--block-background-fill); border: 1px solid var(--border-color-primary);
  border-radius: 6px; padding: 18px 18px 14px; gap: 14px; }
#metricas:has(.prose:empty) { display: none; }
#verificacion h2 { margin: 0; font-size: 1.12rem; font-weight: 700; letter-spacing: -0.01em; }
#verificacion .ayuda { color: var(--sutil); font-size: .88rem; margin: 3px 0 0; line-height: 1.45; }
.recibo { display: flex; flex-wrap: wrap; border-top: 1px solid var(--border-color-primary);
  border-bottom: 1px solid var(--border-color-primary); }
.recibo div { flex: 1 1 0; min-width: 74px; padding: 10px 12px; display: flex; flex-direction: column; }
.recibo div + div { border-left: 1px solid var(--border-color-primary); }
.recibo b { font-family: var(--font); font-size: 1.3rem; font-weight: 700; letter-spacing: -0.02em; font-variant-numeric: tabular-nums; }
.recibo span { color: var(--sutil); font-size: .8rem; }
.avisos { display: flex; flex-direction: column; gap: 4px; margin-top: 8px; font-size: .86rem; }
.aviso { display: flex; align-items: center; gap: 6px; color: var(--body-text-color); }
.aviso .icono { color: var(--acento); }
.aviso.grave .icono { color: var(--error-text-color); }
.estado { display: flex; align-items: center; gap: 8px; color: var(--sutil); font-size: .92rem; padding: 6px 0; }
.estado .icono { color: var(--color-accent); }
#vacio { color: var(--sutil); border: 1px dashed var(--border-color-primary); border-radius: 6px;
  padding: 18px 18px 6px; font-size: .9rem; }
#vacio ol { padding-left: 1.2em; margin: 6px 0 0; }
#vacio li { margin-bottom: 6px; }
/* Diagrama de tablas (Mermaid): los rellenos vienen fijos en el SVG; se sobrescriben con variables por modo.
   Gradio antepone su propio prefijo a estas reglas, así que solo las variables cambian entre modos. */
:root { --er-texto: #14303a; --er-cabecera: #d5e9ec; --er-fila-a: #ffffff; --er-fila-b: #eef6f7;
  --er-borde: #1c5d6b; --er-linea: #5b6f6b; --er-fondo: #e8edeb; }
.dark { --er-texto: #e3ece9; --er-cabecera: #174b57; --er-fila-a: #152a2f; --er-fila-b: #10242a;
  --er-borde: #448f9d; --er-linea: #93a8a3; --er-fondo: #0f1e22; }
.mermaid svg:not(#_):not(#__) foreignObject * { color: var(--er-texto) !important; }
.mermaid svg:not(#_):not(#__) .edgeLabel, .mermaid svg:not(#_):not(#__) .labelBkg {
  background-color: var(--er-fondo) !important; }
.mermaid svg:not(#_):not(#__) .outer-path path:not([fill="none"]) { fill: var(--er-cabecera) !important; }
.mermaid svg:not(#_):not(#__) .row-rect-odd path:not([fill="none"]) { fill: var(--er-fila-a) !important; }
.mermaid svg:not(#_):not(#__) .row-rect-even path:not([fill="none"]) { fill: var(--er-fila-b) !important; }
.mermaid svg:not(#_):not(#__) .node path[stroke]:not([stroke="none"]) { stroke: var(--er-borde) !important; }
.mermaid svg:not(#_):not(#__) .relationshipLine, .mermaid svg:not(#_):not(#__) .edgePaths path {
  stroke: var(--er-linea) !important; }
.mermaid svg:not(#_):not(#__) marker path, .mermaid svg:not(#_):not(#__) marker circle {
  stroke: var(--er-linea) !important; fill: var(--er-fondo) !important; }
.girando { animation: girar 1s linear infinite; }
@keyframes girar { to { transform: rotate(360deg); } }
@media (prefers-reduced-motion: reduce) { .girando { animation: none; } }
"""


# ---------- formato ----------
def _estado(texto: str = "") -> str:
    """Contenido del panel de verificación: vacío, o un indicador de trabajo en curso."""
    if not texto:
        return ""
    return f'<div class="estado">{_icono("cargando", "girando")}{html.escape(texto)}</div>'


def _contenido_paso(p: dict) -> str:
    partes = []
    pensamiento = (p.get("pensamiento") or "").split("<code>")[0].replace("Thought:", "").strip()
    if pensamiento:
        partes.append(f"_{pensamiento[:600]}_")
    if p["codigo"]:
        partes.append(f"```python\n{p['codigo']}\n```")
    if p["observacion"]:
        partes.append(f"**Observación**\n```\n{p['observacion'][:1500]}\n```")
    if p["error"]:
        partes.append(f"**Error** (el agente lo ve y se corrige): `{p['error'][:400]}`")
    return "\n\n".join(partes) or "_(paso sin contenido)_"


def _miles(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def _metricas(out: dict) -> str:
    n_err = sum(1 for c in out["consultas"] if not c["ok"])
    celdas = [
        (out["n_pasos"], "pasos"),
        (f"{out['segundos']} s", "tiempo"),
        (len(out["consultas"]), "consultas SQL"),
        (_miles(out["tokens_entrada"] + out["tokens_salida"]), "tokens"),
    ]
    html_celdas = "".join(f"<div><b>{html.escape(str(v))}</b><span>{t}</span></div>" for v, t in celdas)
    avisos = []
    if n_err:
        texto = ("1 consulta falló y el agente la corrigió" if n_err == 1
                 else f"{n_err} consultas fallaron y el agente las corrigió")
        avisos.append(("alerta", texto, ""))
    if out.get("estado") == "max_steps_error":
        avisos.append(("alto", "El agente agotó los pasos: revisa la respuesta con cuidado", "grave"))
    html_avisos = "".join(f'<div class="aviso {c}">{_icono(i)}{html.escape(t)}</div>' for i, t, c in avisos)
    return f'<div class="recibo">{html_celdas}</div>' + (f'<div class="avisos">{html_avisos}</div>' if avisos else "")


def _tabla_resultado(sql: str | None) -> pd.DataFrame | None:
    """Reutiliza el DataFrame que el agente ya obtuvo; si no coincide, ejecuta la SQL de nuevo."""
    if not sql:
        return None
    df = T.REGISTRO.resultados.get(sql.strip())
    if df is None:
        try:
            df = db.ejecutar(sql, max_filas=200)
        except Exception as e:
            return pd.DataFrame({"error": [str(e)]})
    return df.head(200)


def _csv(df: pd.DataFrame | None) -> str | None:
    if df is None or df.empty or list(df.columns) == ["error"]:
        return None
    ruta = Path(tempfile.mkdtemp()) / "resultado.csv"
    df.to_csv(ruta, index=False, encoding="utf-8-sig")
    return str(ruta)


# ---------- lógica ----------
def responder(pregunta: str, historial: list, mantener_contexto: bool, agente):
    """Generador: va actualizando el chat con cada paso del agente y al final llena el panel de detalle."""
    pregunta = (pregunta or "").strip()
    if not pregunta:
        yield gr.skip(), gr.skip(), gr.skip(), gr.skip(), gr.skip(), gr.skip(), gr.skip(), gr.skip(), agente
        return

    historial = list(historial or []) + [{"role": "user", "content": pregunta}]
    bloqueo = (gr.update(value="", interactive=False), gr.update(interactive=False, value="Pensando…"))

    try:
        agente = agente or crear_agente(verbosidad=1)
    except RuntimeError as e:  # credenciales faltantes
        historial.append({"role": "assistant", "content": f"**Error:** {e}"})
        yield historial, gr.update(interactive=True), gr.update(interactive=True, value="Enviar"), \
            gr.skip(), gr.skip(), gr.skip(), gr.skip(), gr.skip(), agente
        return

    id_padre = f"razonamiento-{len(historial)}"
    padre = {"role": "assistant", "content": "",
             "metadata": {"title": "El agente está trabajando", "id": id_padre, "status": "pending"}}
    historial.append(padre)
    sin_detalle = (gr.update(visible=False),) * 4  # sql, tabla, descarga, guía vacía
    yield (historial, *bloqueo, _estado("El agente está leyendo la pregunta…"), *sin_detalle, agente)

    out: dict = {}
    for tipo, dato in consultar_stream(pregunta, agente, reiniciar=not mantener_contexto):
        if tipo == "paso":
            titulo = f"Paso {dato['paso']}" + (" (con error, se corrige)" if dato["error"] else "")
            historial.append({"role": "assistant", "content": _contenido_paso(dato),
                              "metadata": {"title": titulo, "parent_id": id_padre}})
            yield (historial, *bloqueo, _estado(f"Paso {dato['paso']} terminado, sigue trabajando…"),
                   *sin_detalle, agente)
        else:
            out = dato

    padre["metadata"] = {"title": f"Cómo llegó a la respuesta ({out['n_pasos']} pasos)", "id": id_padre,
                         "status": "done", "duration": out["segundos"]}
    if out["error"]:
        historial.append({"role": "assistant", "content": f"**Error del proveedor del modelo:** {out['error']}"})
    else:
        historial.append({"role": "assistant", "content": out["respuesta"] or "_(sin respuesta)_"})
    if out.get("grafica"):
        historial.append({"role": "assistant", "content": {"path": out["grafica"]}})

    tabla = _tabla_resultado(out.get("sql"))
    csv = _csv(tabla)
    yield (historial,
           gr.update(interactive=True), gr.update(interactive=True, value="Enviar"),
           _metricas(out),
           gr.update(value=out.get("sql") or "", visible=bool(out.get("sql"))),
           gr.update(value=tabla, visible=tabla is not None),
           gr.update(value=csv, visible=csv is not None),
           gr.update(visible=not out.get("sql")),
           agente)


def nueva_conversacion():
    """Limpia el chat y descarta el agente de la sesión (se crea uno nuevo, sin memoria)."""
    return ([], _estado(), gr.update(value="", visible=False),
            gr.update(value=None, visible=False), gr.update(value=None, visible=False),
            gr.update(visible=True), None)


# ---------- esquema ----------
def _diagrama_er(esq: dict) -> str:
    tema = ("%%{init: {'theme': 'base', 'themeVariables': {'primaryColor': '#d5e9ec', 'primaryBorderColor': '#1c5d6b', "
            "'primaryTextColor': '#14303a', 'lineColor': '#5b6f6b', 'tertiaryColor': '#ffffff'"
            "}}}%%")
    lineas = ["```mermaid", tema, "erDiagram"]
    for t, info in esq.items():
        lineas.append(f"    {t} {{")
        fks = {f for f, _, _ in info["fks"]}
        for nombre, tipo, pk in info["columnas"]:
            marca = " PK" if pk else (" FK" if nombre in fks else "")
            lineas.append(f"        {(tipo or 'TEXT').split('(')[0].replace(' ', '_')} {nombre}{marca}")
        lineas.append("    }")
    for t, info in esq.items():
        for _, destino, _ in info["fks"]:
            lineas.append(f"    {destino} ||--o{{ {t} : tiene")
    lineas.append("```")
    return "\n".join(lineas)


def construir_esquema():
    esq = db.esquema()
    gr.Markdown("Estas son las tablas que el agente puede consultar: una base **sintética** de una tienda en línea "
                "colombiana (2024-2025), abierta en modo solo lectura. Abre una tabla para ver sus columnas.")
    gr.Markdown(_diagrama_er(esq))
    for t, info in esq.items():
        fk = {f: f"{dest}.{col}" for f, dest, col in info["fks"]}
        df = pd.DataFrame([{"columna": n, "tipo": tipo, "llave": "PK" if pk else ("FK → " + fk[n] if n in fk else "")}
                           for n, tipo, pk in info["columnas"]])
        with gr.Accordion(f"{t}  ({_miles(info['filas'])} filas)", open=False):
            gr.Dataframe(df, interactive=False, show_label=False)
            gr.Code(info["ddl"], language="sql", show_label=False, buttons=["copy"])


# ---------- interfaz ----------
VACIO = """**Cómo verificar una respuesta**

1. Lee la respuesta en el chat.
2. Revisa aquí la SQL que ejecutó el agente.
3. Compara las filas que obtuvo con lo que afirma. Si te sirven, descárgalas en CSV.
"""


def _ejemplos_chat() -> list[dict]:
    colores = {"base": "#1c5d6b", "grafica": "#1c5d6b", "alerta": "#b07a0c", "candado": "#5b6f6b"}
    return [{"display_text": f"{cat}: {corto}", "text": completa, "icon": _archivo_icono(ico, colores[ico])}
            for cat, ico, corto, completa in EJEMPLOS]


def elegir_ejemplo(evt: gr.SelectData) -> str:
    return evt.value["text"]


def construir_ui() -> gr.Blocks:
    with gr.Blocks(title="Agente analista de datos") as demo:
        gr.HTML(
            '<header id="encabezado"><div><h1>Agente analista de datos</h1>'
            "<p>Pregunta en español por las ventas de la tienda. El agente escribe la SQL, la corrige si falla, "
            "grafica, busca anomalías y te muestra con qué datos respondió.</p></div>"
            f"<dl><div><dt>Modelo</dt><dd>{_icono('bot')}{html.escape(nombre_modelo())}</dd></div>"
            f"<div><dt>Acceso a la base</dt><dd>{_icono('candado')}Solo lectura</dd></div>"
            f"<div><dt>Datos</dt><dd>{_icono('matraz')}Sintéticos</dd></div></dl>"
            "</header>")
        agente = gr.State(None)  # un agente por sesión del navegador

        with gr.Tab("Consultar"):
            with gr.Row(equal_height=False):
                with gr.Column(scale=3):
                    chat = gr.Chatbot(
                        show_label=False, elem_id="chat", height="calc(100vh - 390px)", min_height=420,
                        buttons=["copy"], layout="bubble", examples=_ejemplos_chat(),
                        placeholder="## ¿Qué quieres saber de las ventas?\n"
                                    "Escribe tu pregunta abajo o elige una de estas para empezar.",
                    )
                    with gr.Row(elem_id="compositor"):
                        pregunta = gr.Textbox(show_label=False, lines=1, max_lines=4, scale=6, autofocus=True,
                                              placeholder="Ej.: ¿Cuáles fueron los ingresos de 2025 por categoría?")
                        enviar = gr.Button("Enviar", variant="primary", scale=0, min_width=120,
                                           icon=_archivo_icono("enviar", "#ffffff"))
                    with gr.Row(elem_id="opciones"):
                        contexto = gr.Checkbox(label="Recordar la conversación para preguntas de seguimiento",
                                               value=False, elem_id="recordar", container=False)
                        limpiar = gr.Button("Nueva conversación", size="sm", variant="secondary", scale=0,
                                            min_width=170, icon=_archivo_icono("papelera", "#5b6f6b"))

                with gr.Column(scale=2, elem_id="verificacion"):
                    gr.HTML('<h2>Verificación</h2><p class="ayuda">Los datos detrás de la última respuesta.</p>')
                    metricas = gr.HTML(_estado(), elem_id="metricas")
                    vacio = gr.Markdown(VACIO, elem_id="vacio")
                    sql = gr.Code(label="SQL que ejecutó el agente", language="sql-sqlite", visible=False,
                                  buttons=["copy"])
                    tabla = gr.Dataframe(label="Filas obtenidas (máx. 200)", wrap=True, visible=False,
                                         interactive=False, max_height=360, buttons=["fullscreen", "copy"])
                    descarga = gr.DownloadButton("Descargar filas en CSV", visible=False, size="sm",
                                                 icon=_archivo_icono("descargar", "#5b6f6b"))

            entradas = [pregunta, chat, contexto, agente]
            salidas = [chat, pregunta, enviar, metricas, sql, tabla, descarga, vacio, agente]
            # concurrency_id compartido: una sola consulta a la vez (las herramientas usan un registro global)
            opciones = dict(concurrency_limit=1, concurrency_id="agente", show_progress="hidden")
            for evento in (enviar.click, pregunta.submit):
                evento(responder, entradas, salidas, **opciones)
            # Al elegir un ejemplo se envía de inmediato
            chat.example_select(elegir_ejemplo, None, pregunta, queue=False).then(responder, entradas, salidas,
                                                                                **opciones)
            limpiar.click(nueva_conversacion, None, [chat, metricas, sql, tabla, descarga, vacio, agente])

        with gr.Tab("Tablas de la base"):
            construir_esquema()
    return demo


_FUENTE = [gr.themes.GoogleFont("Schibsted Grotesk"), "ui-sans-serif", "system-ui", "sans-serif"]
TEMA = gr.themes.Base(
    primary_hue=gr.themes.Color(c50="#eef6f7", c100="#d5e9ec", c200="#a9d1d8", c300="#74b1bc", c400="#448f9d",
                                c500="#2a7383", c600="#1c5d6b", c700="#174b57", c800="#133c46", c900="#102f37",
                                c950="#0a1f25"),
    neutral_hue=gr.themes.Color(c50="#f4f7f6", c100="#e8edeb", c200="#d6dedb", c300="#c9d3cf", c400="#94a5a0",
                                c500="#5b6f6b", c600="#455753", c700="#33433f", c800="#1f3035", c900="#152a2f",
                                c950="#0f1e22"),
    radius_size=gr.themes.sizes.radius_sm, font=_FUENTE,
    font_mono=[gr.themes.GoogleFont("JetBrains Mono"), "ui-monospace", "monospace"],
).set(
    body_background_fill="#e8edeb", body_background_fill_dark="#0f1e22",
    body_text_color="#14303a", body_text_color_dark="#e3ece9",
    block_background_fill="#ffffff", block_background_fill_dark="#152a2f",
    block_border_color="#c9d3cf", block_border_color_dark="#29434a",
    border_color_primary="#c9d3cf", border_color_primary_dark="#29434a",
    block_shadow="none", block_shadow_dark="none",
    input_background_fill="#ffffff", input_background_fill_dark="#10242a",
    input_border_color_focus="#1c5d6b", input_border_color_focus_dark="#74b1bc",
    button_primary_background_fill="#1c5d6b", button_primary_background_fill_hover="#174b57",
    button_primary_background_fill_dark="#2a7383", button_primary_background_fill_hover_dark="#448f9d",
    button_primary_text_color="#ffffff", button_primary_text_color_dark="#ffffff",
    button_secondary_background_fill="#ffffff", button_secondary_background_fill_dark="#1f3035",
    button_secondary_border_color="#c9d3cf", button_secondary_border_color_dark="#29434a",
    color_accent="#1c5d6b", color_accent_soft="#d5e9ec", color_accent_soft_dark="#133c46",
    input_background_fill_focus_dark="#10242a", checkbox_label_background_fill="transparent",
    checkbox_label_background_fill_dark="transparent",
)

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--share", action="store_true")
    ap.add_argument("--port", type=int, default=7860)
    a = ap.parse_args()
    construir_ui().queue(default_concurrency_limit=4).launch(share=a.share, server_port=a.port, theme=TEMA, css=CSS)
