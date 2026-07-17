"""CLI del agente QA.

Uso:
  python -m qa_agent "Como usuario quiero ... (descripción del caso a automatizar)"
  python -m qa_agent --inventario      # solo muestra el inventario (no usa LLM)
"""

import argparse
import asyncio
import sys

if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="qa_agent",
        description="Automatiza casos de prueba nuevos reutilizando el proyecto Cucumber+POM+Playwright existente.",
    )
    parser.add_argument("caso", nargs="?", help="Descripción del caso de prueba a automatizar")
    parser.add_argument(
        "-p",
        "--proyecto",
        default=None,
        help="Ruta del proyecto de automatización objetivo (por defecto, PROJECT_DIR del .env)",
    )
    parser.add_argument(
        "--inventario",
        action="store_true",
        help="Muestra el inventario del proyecto y termina (no requiere LLM)",
    )
    return parser.parse_args()


async def _run_agent(caso: str) -> None:
    from .agent import build_agent

    agent = build_agent()
    print("🤖 Agente QA trabajando... (esto puede tardar varios minutos)\n")

    stream = agent.run(caso, stream=True)
    async for update in stream:
        for content in getattr(update, "contents", None) or []:
            kind = type(content).__name__
            if kind == "FunctionCallContent" and getattr(content, "name", None):
                print(f"\n🔧 [herramienta] {content.name}", flush=True)
        text = getattr(update, "text", None)
        if text:
            print(text, end="", flush=True)
    print("\n\n✅ Terminado.")


def main() -> None:
    args = _parse_args()

    from .config import init_profile

    profile = init_profile(args.proyecto)
    print(f"📁 Proyecto objetivo: {profile.root} ({profile.build_tool})\n")

    if args.inventario:
        from .indexer import build_inventory

        print(build_inventory())
        return

    if not args.caso:
        print("Debes indicar la descripción del caso. Ejemplo:")
        print('  python -m qa_agent "Verificar que al agregar dos productos al carrito el badge muestra 2"')
        sys.exit(1)

    asyncio.run(_run_agent(args.caso))


if __name__ == "__main__":
    main()
