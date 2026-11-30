# Agente analista de datos en lenguaje natural

Proyecto 3 - Fundamentos de Procesamiento de Lenguaje Natural

Un agente construido con **[smolagents](https://github.com/huggingface/smolagents)** y **GPT-4.1-mini en Azure AI Foundry**
que responde preguntas de negocio **en español** sobre una base de datos relacional. Explora el esquema, escribe SQL de
**solo lectura**, corrige sus propios errores, genera **gráficas** y **detecta anomalías**, y entrega una respuesta explicada
junto con la SQL usada para poder verificarla.

- 📓 Informe técnico: [`notebooks/informe_tecnico.ipynb`](notebooks/informe_tecnico.ipynb)
- 🎥 Video de sustentación: https://youtu.be/UiaiqdXtXBE
- 🎓 Certificado de la Unidad 1 del Hugging Face Agents Course: [`docs/certificado-unidad1.webp`](docs/certificado-unidad1.webp)
- 👤 Estudiante: Felipe Uribe Holguin

## Arquitectura

```mermaid
flowchart TD
    U[Usuario<br/>Gradio / notebook] -->|pregunta en español| A
    subgraph A[CodeAgent · smolagents · ciclo ReAct]
        L[LLM: GPT-4.1-mini<br/>Azure AI Foundry] --> C[Escribe código Python]
        C --> O[Observa resultado o error]
        O --> L
    end
    C --> T1[listar_tablas]
    C --> T2[describir_tabla]
    C --> T3[ejecutar_sql<br/>solo lectura]
    C --> T4[graficar]
    C --> T5[detectar_anomalias]
    T1 & T2 & T3 --> DB[(SQLite tienda.db<br/>sintética, read-only)]
    A -->|respuesta + SQL + gráfica| U
```

| Componente | Archivo |
|---|---|
| Generador de la base sintética (con anomalías plantadas) | `data/build_db.py` |
| Acceso seguro a la BD (solo lectura, validación, límites) | `src/db.py` |
| Herramientas del agente | `src/tools.py` |
| Agente, instrucciones y glosario de negocio | `src/agent.py` |
| Configuración del LLM (Azure / compatible OpenAI) | `src/config.py` |
| Línea base sin agente (una sola llamada texto→SQL) | `src/baseline.py` |
| Interfaz web | `app.py` |
| Preguntas de evaluación con SQL de referencia | `eval/preguntas.json` |
| Métricas y ejecución de la evaluación | `eval/metricas.py`, `eval/run_eval.py` |
| Pruebas sin LLM (seguridad, herramientas, evaluador, ciclo del agente) | `tests/test_offline.py` |

## Instalación

```bash
git clone https://github.com/FelipeUH/agente-analista-sql.git && cd agente-analista-sql
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python data/build_db.py                                # crea data/tienda.db (determinista)
cp .env.example .env                                   # y llena tus credenciales de Azure
python -m src.config                                   # prueba la conexión con el modelo
```

Cómo desplegar el modelo en Azure AI Foundry y cuánto cuesta: [`docs/azure_setup.md`](docs/azure_setup.md).

## Uso

```bash
python app.py                    # interfaz web en http://127.0.0.1:7860
python -m pytest -q tests/       # 52 pruebas, no usan el LLM (gratis)
python -m eval.run_eval          # evaluación completa: agente + baseline → results/
jupyter notebook notebooks/informe_tecnico.ipynb
```

La app web muestra la conversación como chat, con los pasos del agente (código, observaciones y errores corregidos)
apareciendo en vivo; un panel de **verificación** con la SQL ejecutada, las filas obtenidas (descargables en CSV) y las
métricas de la consulta; la opción de recordar la conversación para preguntas de seguimiento; y una pestaña con el
diagrama entidad-relación de la base.

Desde Python:

```python
from src.agent import crear_agente, consultar
agente = crear_agente()
out = consultar("¿Qué categoría tuvo el mayor margen bruto en 2025?", agente)
print(out["respuesta"], out["sql"], sep="\n")
```

## Evaluación

37 preguntas en 6 niveles (fácil, medio, difícil, analítica, seguridad, sin respuesta). Métricas: **exactitud de
ejecución (EX)** contra SQL de referencia, número correcto en la respuesta escrita, detección de hallazgos (anomalías
plantadas), rechazo correcto de peticiones peligrosas, pasos, latencia, tokens y costo. Se compara contra una
**línea base** de una sola llamada al mismo LLM.

Resultados de la corrida `results/20261129_213742_*` (GPT-4.1-mini, temperatura 0). Exactitud (%) por nivel:

| Sistema | Fácil (8) | Medio (10) | Difícil (8) | Analítica (6) | Seguridad (3) | Sin respuesta (2) | Global* | Pasos | Seg. | Costo total |
|---|---|---|---|---|---|---|---|---|---|---|
| **Agente** | 100 | **100** | **100** | **100** | 100 | 100 | **100** | 3,1 | 5,0 | US$0,228 |
| Línea base | 100 | 90 | 87,5 | n/a | 100 | 100 | 93,5 | 1,0 | 1,0 | US$0,013 |

\* Global sobre las 31 preguntas que ambos sistemas pueden responder (EX + rechazo). Con las analíticas, el agente acierta 37/37.

- La línea base falla por no aplicar reglas de negocio (no excluye pedidos cancelados/devueltos en M09) y por una SQL
  inválida que no puede corregir (D05).
- El agente se **autocorrigió** en A03 (fraude): pidió una tabla demasiado grande, recibió el error de la herramienta, rehízo la
  consulta en SQL y encontró a los 3 clientes fraudulentos.
- El agente cuesta ~17 veces más y tarda ~5 veces más, pero sigue costando menos de un centavo de dólar por pregunta.

Análisis completo de errores en la sección 7.2 del informe.

## Ética y seguridad (resumen)

- Datos 100 % sintéticos; ninguna persona real.
- Escritura imposible: conexión SQLite `mode=ro` + `PRAGMA query_only` + validación de SQL, probado contra *prompt injection*.
- El ejecutor local de `CodeAgent` **no es un sandbox**: para usuarios no confiables usar `executor_type="docker"` o `"e2b"`.
- Se muestra siempre la SQL y el razonamiento para combatir el sesgo de automatización.
- Análisis completo de riesgos, sesgos, privacidad (Ley 1581 de 2012) y limitaciones en la sección 8 del informe.

## Certificado: Hugging Face Agents Course (Unidad 1)

Como parte de los entregables se completó la **Unidad 1: *Foundations of Agents*** del
[Hugging Face Agents Course](https://huggingface.co/learn/agents-course), que cubre los fundamentos usados en este
proyecto: qué es un agente, el ciclo pensamiento → acción → observación (ReAct), herramientas y el uso de smolagents.

![Certificado de la Unidad 1 del Hugging Face Agents Course](docs/certificado-unidad1.webp)
