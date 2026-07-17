# QA Agent — Automatización de casos con Microsoft Agent Framework

Agente construido con **Microsoft Agent Framework (Python)** que automatiza casos de
prueba nuevos sobre **cualquier proyecto Java de Cucumber + Page Object Model**
(Playwright o Selenium, Maven o Gradle), reutilizando los features, steps y page
objects que ya existen.

El agente **descubre solo** la estructura del proyecto objetivo (dónde viven los
features, los steps y los pages, y con qué build tool se ejecuta) y aprende las
convenciones leyendo el código existente — no hay nada cableado a un proyecto
específico.

## Qué hace

Dada la descripción de un caso en lenguaje natural, el agente:

1. **Indexa el proyecto base** (`obtener_inventario_proyecto`): features, escenarios,
   expresiones Gherkin de los steps y métodos públicos de los page objects.
2. **Reutiliza** los steps y page objects existentes; lee los archivos de referencia
   para imitar las convenciones (PicoContainer + `TestContext`, locators `data-test`,
   `PlaywrightAssertions`).
3. **Explora la aplicación real** con Playwright (`explorar_pagina`) para descubrir
   locators reales cuando una pantalla no tiene page object.
4. **Genera** el escenario Gherkin (etiquetado `@generado`), los steps faltantes y los
   page objects nuevos/extendidos, escribiéndolos dentro de `src/test` del proyecto Java.
5. **Ejecuta y valida** con Maven (`ejecutar_pruebas`, filtrado por tag o feature) y,
   si falla, lee el error, corrige y reintenta (máx. 4 intentos).

## Estructura

```
qa_agent/
  profile.py           # auto-descubrimiento del proyecto objetivo (build tool, features, steps, pages)
  config.py            # proveedor LLM y perfil activo (desde .env / --proyecto)
  indexer.py           # indexado determinista del proyecto Java (sin LLM)
  llm.py               # fábrica del chat client según LLM_PROVIDER
  anthropic_client.py  # cliente Claude para MAF (SDK oficial de Anthropic)
  tools.py             # herramientas del agente (inventario, leer/escribir, maven/gradle, explorador)
  agent.py             # instrucciones construidas desde el perfil + construcción del Agent
  __main__.py          # CLI
```

## Configuración

1. Crear el entorno (ya hecho si existe `.venv`):

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\pip install -r requirements.txt
   .\.venv\Scripts\python -m playwright install chromium
   ```

2. Copiar `.env.example` a `.env` y configurar:
   - `TESTAGENT_DIR`: ruta del proyecto Java (por defecto `...\Documentos\TestAgent`).
   - `LLM_PROVIDER` y las credenciales del proveedor elegido:

   | Proveedor | `LLM_PROVIDER` | Variables |
   |---|---|---|
   | **Claude (Anthropic)** — recomendado | `claude` | `ANTHROPIC_API_KEY` (opcional `ANTHROPIC_MODEL`, por defecto `claude-opus-4-8`) |
   | **GitHub Models** (cuenta/suscripción Copilot) | `github_models` | `GITHUB_TOKEN` (PAT con permiso `models:read`), opcional `GITHUB_MODELS_MODEL` (por defecto `openai/gpt-4.1`) |
   | OpenAI | `openai` | `OPENAI_API_KEY`, `OPENAI_CHAT_MODEL_ID` |
   | Azure OpenAI | `azure_openai` | `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_API_KEY`, `AZURE_OPENAI_CHAT_DEPLOYMENT_NAME` |
   | Compatible (Ollama, gateway…) | `openai_compatible` | `OPENAI_BASE_URL`, `OPENAI_CHAT_MODEL_ID` |

   Notas sobre los dos proveedores principales:
   - **Claude**: MAF no trae integración oficial con Anthropic, así que el proyecto
     incluye `anthropic_client.py`, un chat client propio sobre el SDK oficial
     `anthropic` con soporte de tool use, adaptive thinking y streaming.
   - **GitHub Models**: es el endpoint de inferencia de GitHub
     (`https://models.github.ai/inference`); los límites de uso dependen de tu plan
     de Copilot. Sirve modelos de OpenAI, Meta, Mistral, etc. — **no** sirve modelos
     Claude; si quieres Claude, usa el proveedor `claude` con API key de Anthropic.

## Uso

```powershell
# Sobre el proyecto por defecto (PROJECT_DIR del .env)
.\.venv\Scripts\python -m qa_agent "Verificar que al agregar dos productos al carrito el badge muestra 2"

# Sobre cualquier otro proyecto, con -p / --proyecto
.\.venv\Scripts\python -m qa_agent -p C:\ruta\a\otro\proyecto "descripción del caso"

# Ver el inventario reutilizable de un proyecto (no consume LLM)
.\.venv\Scripts\python -m qa_agent --inventario -p C:\ruta\a\otro\proyecto
```

### Notas por proyecto: `qa-agent.md`

Si en la raíz del proyecto objetivo existe un archivo `qa-agent.md`, su contenido
se inyecta en las instrucciones del agente. Úsalo para lo que el código no revela:
URL de la aplicación, credenciales de prueba, reglas del equipo, etc. Ejemplo en
`TestAgent/qa-agent.md`.

El agente imprime en vivo las herramientas que va usando y termina con un resumen de
qué reutilizó, qué archivos creó/modificó y el resultado de la ejecución de Maven.

Los escenarios generados quedan etiquetados con `@generado`, así puedes ejecutarlos
a mano en el proyecto Java:

```powershell
cd $env:TESTAGENT_DIR
mvn test "-Dcucumber.filter.tags=@generado"
```

## Notas y límites

- El agente **solo escribe dentro de `src/test`** del proyecto Java; nunca toca el
  `pom.xml` ni el código fuente principal.
- Requiere Maven en el PATH (verificado: 3.9.6) y Java 21.
- La validación ejecuta el navegador en headless (`HEADLESS=true` en `.env`).
- El paquete usado es `agent-framework-core` 1.10 (API `Agent` + `OpenAIChatClient`);
  si actualizas el framework revisa los cambios de API, aún evoluciona rápido.
