"""Descubrimiento automático de la estructura de un proyecto de automatización.

Dado el directorio raíz de un proyecto Cucumber + POM + Playwright (Java),
detecta el build tool, dónde viven los features, los step definitions y los
page objects, y carga notas específicas del proyecto si existe `qa-agent.md`.
"""

from dataclasses import dataclass, field
from pathlib import Path

_EXCLUDED_DIRS = {"target", "build", ".git", ".idea", "node_modules", "out"}


def _not_excluded(path: Path) -> bool:
    return not (_EXCLUDED_DIRS & set(path.parts))


@dataclass
class ProjectProfile:
    root: Path
    build_tool: str                      # "maven" | "gradle"
    features_dir: str                    # relativo a root
    steps_dirs: list[str] = field(default_factory=list)
    pages_dirs: list[str] = field(default_factory=list)
    writable_root: str = "src/test"
    notes: str = ""                      # contenido de <root>/qa-agent.md

    def describe(self) -> str:
        return (
            f"Raíz del proyecto: {self.root}\n"
            f"Build tool: {self.build_tool}\n"
            f"Features (Gherkin): {self.features_dir}\n"
            f"Step definitions: {', '.join(self.steps_dirs) or '(no detectados)'}\n"
            f"Page objects: {', '.join(self.pages_dirs) or '(no detectados)'}"
        )


def discover(root: str | Path) -> ProjectProfile:
    root = Path(root).resolve()
    if not root.is_dir():
        raise ValueError(f"No existe el directorio de proyecto: {root}")

    if (root / "pom.xml").is_file():
        build_tool = "maven"
    elif (root / "build.gradle").is_file() or (root / "build.gradle.kts").is_file():
        build_tool = "gradle"
    else:
        raise ValueError(
            f"No se encontró pom.xml ni build.gradle en {root}. "
            "¿Es la raíz de un proyecto Maven/Gradle?"
        )

    features = [p for p in root.rglob("*.feature") if _not_excluded(p.relative_to(root))]
    if not features:
        raise ValueError(f"No se encontraron archivos .feature en {root}.")
    features_dir = _common_dir(root, features)

    steps_files: list[Path] = []
    pages_files: list[Path] = []
    for java in root.rglob("*.java"):
        rel = java.relative_to(root)
        if not _not_excluded(rel) or "src/test" not in rel.as_posix():
            continue
        text = java.read_text(encoding="utf-8", errors="replace")
        if "io.cucumber.java." in text and ("cucumber.java.es" in text or "cucumber.java.en" in text):
            steps_files.append(java)
        elif "com.microsoft.playwright" in text or "org.openqa.selenium" in text:
            # Page objects y clases de soporte, sea Playwright o Selenium
            pages_files.append(java)

    steps_dirs = sorted({p.parent.relative_to(root).as_posix() for p in steps_files})
    pages_dirs = sorted(
        {p.parent.relative_to(root).as_posix() for p in pages_files}
        - set(steps_dirs)
    )

    notes_file = root / "qa-agent.md"
    notes = notes_file.read_text(encoding="utf-8", errors="replace") if notes_file.is_file() else ""

    return ProjectProfile(
        root=root,
        build_tool=build_tool,
        features_dir=features_dir,
        steps_dirs=steps_dirs,
        pages_dirs=pages_dirs,
        notes=notes,
    )


def _common_dir(root: Path, files: list[Path]) -> str:
    import os

    common = Path(os.path.commonpath([str(f.parent) for f in files]))
    return common.relative_to(root).as_posix()
