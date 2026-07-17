"""Herramientas que el agente puede invocar.

Cada función es una tool de Microsoft Agent Framework: el esquema se genera
automáticamente a partir de la firma y las anotaciones.
"""

import json
import subprocess
from pathlib import Path
from typing import Annotated

from pydantic import Field

from .config import HEADLESS, get_profile
from .indexer import build_inventory

_OUTPUT_TAIL = 12_000  # caracteres de salida de Maven que se devuelven al agente


def obtener_inventario_proyecto() -> str:
    """Devuelve el inventario del proyecto de pruebas existente: features y
    escenarios, step definitions con sus expresiones Gherkin, y page objects
    con sus métodos públicos. Consúltalo SIEMPRE antes de generar código para
    reutilizar lo que ya existe."""
    return build_inventory()


def _resolve_inside_project(relative_path: str) -> Path:
    root = get_profile().root
    path = (root / relative_path).resolve()
    if not str(path).startswith(str(root)):
        raise ValueError(f"Ruta fuera del proyecto: {relative_path}")
    return path


def leer_archivo(
    ruta: Annotated[str, Field(description="Ruta relativa al proyecto de pruebas, p. ej. 'src/test/java/com/testagent/pages/LoginPage.java'")],
) -> str:
    """Lee un archivo del proyecto de pruebas y devuelve su contenido completo."""
    path = _resolve_inside_project(ruta)
    if not path.is_file():
        return f"ERROR: no existe el archivo {ruta}"
    return path.read_text(encoding="utf-8", errors="replace")


def escribir_archivo(
    ruta: Annotated[str, Field(description="Ruta relativa al proyecto de pruebas, dentro de src/test. P. ej. 'src/test/resources/features/carrito.feature'")],
    contenido: Annotated[str, Field(description="Contenido COMPLETO del archivo. Si el archivo ya existe, debe incluir también todo su contenido previo (escenarios, steps y métodos existentes): se sobreescribe entero.")],
) -> str:
    """Crea o actualiza un archivo dentro de src/test del proyecto de pruebas
    (features, step definitions o page objects)."""
    profile = get_profile()
    path = _resolve_inside_project(ruta)
    writable = (profile.root / profile.writable_root).resolve()
    if not str(path).startswith(str(writable)):
        return f"ERROR: solo se permite escribir dentro de {profile.writable_root}. Ruta rechazada: {ruta}"

    aviso = ""
    if path.is_file():
        anterior = path.read_text(encoding="utf-8", errors="replace")
        if len(contenido) < len(anterior) * 0.6:
            aviso = (
                " ADVERTENCIA: el contenido nuevo es bastante más corto que el anterior "
                f"({len(contenido)} vs {len(anterior)} caracteres). Verifica que no hayas "
                "eliminado escenarios, steps o métodos existentes."
            )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(contenido, encoding="utf-8")
    return f"OK: escrito {ruta} ({len(contenido)} caracteres).{aviso}"


def ejecutar_pruebas(
    tags: Annotated[str, Field(description="Expresión de tags de Cucumber para filtrar, p. ej. '@generado'. Vacío = toda la suite.")] = "",
    feature: Annotated[str, Field(description="Ruta relativa de un .feature para ejecutar solo ese archivo, p. ej. 'src/test/resources/features/carrito.feature'. Vacío = no filtrar por archivo.")] = "",
) -> str:
    """Compila el proyecto y ejecuta las pruebas (Maven o Gradle según el
    proyecto). Devuelve el código de salida y el final de la salida de consola
    (errores de compilación, escenarios fallidos, stacktraces)."""
    profile = get_profile()
    if profile.build_tool == "maven":
        cmd = ["mvn", "-B", "test"]
    else:
        gradlew = profile.root / "gradlew.bat"
        cmd = [str(gradlew) if gradlew.is_file() else "gradle", "test", "--console=plain"]
    cmd.append(f"-Dheadless={'true' if HEADLESS else 'false'}")
    if tags.strip():
        cmd.append(f"-Dcucumber.filter.tags={tags.strip()}")
    if feature.strip():
        cmd.append(f"-Dcucumber.features={feature.strip()}")
    try:
        result = subprocess.run(
            cmd,
            cwd=profile.root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=900,
            shell=True,  # Windows: resuelve mvn.cmd
        )
    except subprocess.TimeoutExpired:
        return "ERROR: la ejecución de Maven superó los 15 minutos y fue cancelada."
    output = (result.stdout or "") + "\n" + (result.stderr or "")
    tail = output[-_OUTPUT_TAIL:]
    status = "ÉXITO" if result.returncode == 0 else f"FALLO (exit code {result.returncode})"
    return f"Resultado: {status}\n--- Salida de Maven (final) ---\n{tail}"


async def explorar_pagina(
    url: Annotated[str, Field(description="URL a explorar, p. ej. 'https://www.saucedemo.com/'")],
    pasos_previos: Annotated[str, Field(description=(
        "Opcional. Lista JSON de acciones para llegar a la pantalla objetivo antes de inspeccionar, "
        "p. ej. '[{\"accion\": \"fill\", \"selector\": \"[data-test=\\'username\\']\", \"valor\": \"standard_user\"}, "
        "{\"accion\": \"click\", \"selector\": \"[data-test=\\'login-button\\']\"}]'. Acciones: fill, click."
    ))] = "",
) -> str:
    """Abre la página real con Playwright (Chromium headless) y devuelve los
    elementos interactivos visibles con sus atributos (data-test, id, name,
    placeholder, texto). Úsala para descubrir locators REALES en lugar de
    inventarlos."""
    from playwright.async_api import async_playwright

    acciones = []
    if pasos_previos.strip():
        try:
            acciones = json.loads(pasos_previos)
        except json.JSONDecodeError as e:
            return f"ERROR: pasos_previos no es JSON válido: {e}"

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page()
        try:
            await page.goto(url, wait_until="load", timeout=30_000)
            for a in acciones:
                accion = a.get("accion")
                selector = a.get("selector", "")
                if accion == "fill":
                    await page.fill(selector, a.get("valor", ""))
                elif accion == "click":
                    await page.click(selector)
                else:
                    return f"ERROR: acción no soportada: {accion}"
            await page.wait_for_load_state("networkidle", timeout=10_000)

            elementos = await page.evaluate(
                """() => {
                    const selectores = 'a, button, input, select, textarea, [role=button], [data-test]';
                    const vistos = new Set();
                    const filas = [];
                    document.querySelectorAll(selectores).forEach(el => {
                        const r = el.getBoundingClientRect();
                        if (r.width === 0 && r.height === 0) return;
                        const info = {
                            tag: el.tagName.toLowerCase(),
                            type: el.getAttribute('type') || undefined,
                            dataTest: el.getAttribute('data-test') || el.getAttribute('data-testid') || undefined,
                            id: el.id || undefined,
                            name: el.getAttribute('name') || undefined,
                            placeholder: el.getAttribute('placeholder') || undefined,
                            clase: el.className && typeof el.className === 'string' ? el.className.split(' ').slice(0, 3).join(' ') : undefined,
                            texto: (el.innerText || el.value || '').trim().slice(0, 60) || undefined,
                        };
                        const clave = JSON.stringify(info);
                        if (!vistos.has(clave)) { vistos.add(clave); filas.push(info); }
                    });
                    return filas.slice(0, 150);
                }"""
            )
            titulo = await page.title()
        except Exception as e:
            return f"ERROR al explorar {url}: {e}"
        finally:
            await browser.close()

    lineas = [f"Página: {url}", f"Título: {titulo}", f"Elementos interactivos ({len(elementos)}):"]
    for el in elementos:
        attrs = ", ".join(f"{k}={v!r}" for k, v in el.items() if v is not None and k != "tag")
        lineas.append(f"- <{el['tag']}> {attrs}")
    return "\n".join(lineas)


ALL_TOOLS = [
    obtener_inventario_proyecto,
    leer_archivo,
    escribir_archivo,
    ejecutar_pruebas,
    explorar_pagina,
]
