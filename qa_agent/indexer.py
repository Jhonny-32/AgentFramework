"""Indexador del proyecto de automatización Java.

Extrae de forma determinista (sin LLM) el inventario reutilizable:
features y escenarios existentes, step definitions con sus expresiones
Gherkin, y page objects con sus métodos públicos.
"""

import re
from pathlib import Path

from .config import get_profile

_STEP_ANNOTATION = re.compile(
    r'@(Dado|Cuando|Entonces|Y|Pero|Given|When|Then|And|But)\s*\(\s*"((?:[^"\\]|\\.)*)"\s*\)'
)
_PUBLIC_METHOD = re.compile(
    r"^\s*public\s+(?:static\s+)?([\w<>\[\],\s]+?)\s+(\w+)\s*\(([^)]*)\)", re.MULTILINE
)
_CLASS_NAME = re.compile(r"\bclass\s+(\w+)")
_SCENARIO = re.compile(r"^\s*(Escenario(?: Esquema)?|Scenario(?: Outline)?):\s*(.+)$", re.MULTILINE)
_FEATURE = re.compile(r"^\s*(Característica|Feature):\s*(.+)$", re.MULTILINE)


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def index_features() -> str:
    profile = get_profile()
    base = profile.root / profile.features_dir
    lines = []
    for f in sorted(base.rglob("*.feature")):
        text = _read(f)
        feature = _FEATURE.search(text)
        title = feature.group(2).strip() if feature else "(sin título)"
        rel = f.relative_to(profile.root).as_posix()
        lines.append(f"- {rel} — Característica: {title}")
        for m in _SCENARIO.finditer(text):
            lines.append(f"    - {m.group(1)}: {m.group(2).strip()}")
    return "\n".join(lines) if lines else "(no hay features)"


def index_steps() -> str:
    profile = get_profile()
    lines = []
    for d in profile.steps_dirs:
        for f in sorted((profile.root / d).glob("*.java")):
            text = _read(f)
            lines.append(f"- {d}/{f.name}:")
            for m in _STEP_ANNOTATION.finditer(text):
                lines.append(f'    - @{m.group(1)}("{m.group(2)}")')
    return "\n".join(lines) if lines else "(no hay step definitions)"


def index_pages() -> str:
    profile = get_profile()
    lines = []
    for d in profile.pages_dirs:
        for f in sorted((profile.root / d).glob("*.java")):
            text = _read(f)
            cls = _CLASS_NAME.search(text)
            name = cls.group(1) if cls else f.stem
            lines.append(f"- {name} ({d}/{f.name}):")
            for m in _PUBLIC_METHOD.finditer(text):
                ret, method, params = m.group(1).strip(), m.group(2), m.group(3).strip()
                lines.append(f"    - {ret} {method}({params})")
    return "\n".join(lines) if lines else "(no hay page objects)"


def build_inventory() -> str:
    profile = get_profile()
    return (
        f"# Inventario del proyecto\n\n{profile.describe()}\n\n"
        f"## Features y escenarios existentes\n{index_features()}\n\n"
        f"## Step definitions existentes\n{index_steps()}\n\n"
        f"## Page objects y clases de soporte\n{index_pages()}\n"
    )
