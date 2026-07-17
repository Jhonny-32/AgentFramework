"""Configuración global y perfil del proyecto activo."""

import os
from pathlib import Path

from dotenv import load_dotenv

from .profile import ProjectProfile, discover

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

LLM_PROVIDER = os.getenv("LLM_PROVIDER", "claude").strip().lower()
HEADLESS = os.getenv("HEADLESS", "true").strip().lower() != "false"

# Proyecto por defecto si no se pasa --proyecto (compatibilidad con TESTAGENT_DIR)
DEFAULT_PROJECT_DIR = os.getenv("PROJECT_DIR") or os.getenv(
    "TESTAGENT_DIR", r"C:/Users/jhonn/OneDrive/Documentos/TestAgent"
)

_profile: ProjectProfile | None = None


def init_profile(project_dir: str | Path | None = None) -> ProjectProfile:
    """Descubre y fija el proyecto sobre el que trabajará el agente."""
    global _profile
    _profile = discover(project_dir or DEFAULT_PROJECT_DIR)
    return _profile


def get_profile() -> ProjectProfile:
    if _profile is None:
        return init_profile()
    return _profile
