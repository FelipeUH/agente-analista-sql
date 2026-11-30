# Desplegar el modelo en Azure AI Foundry (plan Azure for Students)

> La interfaz del portal cambia seguido; si un botón tiene otro nombre, busca la opción equivalente.

## 1. Qué modelo usar y cuánto cuesta

| Modelo | Entrada / salida (USD por 1M tokens) | Recomendación |
|---|---|---|
| **gpt-4.1-mini** | 0,40 / 1,60 | **Recomendado.** Muy bueno escribiendo código y SQL, contexto de 1M. |
| gpt-4o-mini | 0,15 / 0,60 | Plan B si gpt-4.1-mini no está disponible en tu región/suscripción. Algo menos preciso. |
| gpt-4.1 / gpt-4o | ~5 veces más caros | No hace falta para este proyecto. |

**Estimación de costo con gpt-4.1-mini:** cada pregunta al agente usa unos 4-6 pasos y unos 25-40 mil
tokens de entrada (el system prompt de smolagents + el esquema se reenvían en cada paso).
- Una corrida completa de la evaluación (37 preguntas, agente + baseline): **≈ US$0,5**.
- Desarrollo + 3-4 corridas de evaluación + demo del video: **menos de US$5** de tus US$100.

## 2. Pasos

1. Entra a **https://ai.azure.com** con tu cuenta de estudiante.
2. Crea un **proyecto** (Foundry project). Elige una región con buena disponibilidad de modelos OpenAI,
   por ejemplo **East US 2** o **Sweden Central**.
3. Ve a **Model catalog** (Catálogo de modelos), busca `gpt-4.1-mini` → **Deploy** (Implementar).
4. En la configuración del despliegue:
   - Tipo: **Global Standard** (pago por uso; es el más barato).
   - Nombre del despliegue: `gpt-4.1-mini` (este nombre va en `AZURE_OPENAI_DEPLOYMENT`).
   - **Tokens per minute (TPM):** bájalo a ~50K. Esto limita el gasto accidental (por ejemplo, un bucle infinito).
5. Abre el despliegue y copia:
   - **Endpoint** / *Target URI*: algo como `https://<recurso>.openai.azure.com/` → `AZURE_OPENAI_ENDPOINT`
     (solo hasta `.com/`, sin `/openai/deployments/...`).
   - **Key** → `AZURE_OPENAI_API_KEY`.
   - La **api-version** que aparece en el código de ejemplo → `AZURE_OPENAI_API_VERSION`.
6. **Alerta de presupuesto (muy recomendado):** portal.azure.com → *Cost Management* → *Budgets* →
   crea un presupuesto de US$10 con alerta por correo al 50 % y al 90 %.

## 3. Probar la conexión

```bash
cp .env.example .env      # y llena los valores
python -m src.config
```

Errores comunes:
- `404 DeploymentNotFound` → `AZURE_OPENAI_DEPLOYMENT` debe ser el nombre del **despliegue**, no del modelo.
- `401` → clave equivocada o endpoint de otro recurso.
- `429 Too Many Requests` → superaste el TPM; sube el límite o usa `python -m eval.run_eval --pausa 3`.
- `temperature not supported` → estás usando un modelo de razonamiento: deja `TEMPERATURA=` vacío.

## 4. (Opcional) Modelo abierto

Si quieres comparar con un modelo abierto (Llama, Mistral, Phi, DeepSeek) desplegado en Foundry, usa
`PROVEEDOR=openai_compat` con el endpoint compatible con OpenAI que muestra Foundry (ver `.env.example`).
Esto puede ser un buen punto extra en el informe: misma evaluación, dos modelos.
