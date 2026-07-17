"""Fábrica del cliente de chat según el proveedor configurado en .env.

Proveedores soportados:
- claude          → Claude API con el SDK oficial de Anthropic (cliente propio para MAF)
- github_models   → GitHub Models (inferencia con tu cuenta/suscripción GitHub Copilot)
- openai          → OpenAI directo
- azure_openai    → Azure OpenAI
- openai_compatible → cualquier endpoint compatible con la API de OpenAI (Ollama, gateways…)
"""

import os

from .config import LLM_PROVIDER

GITHUB_MODELS_BASE_URL = "https://models.github.ai/inference"


def create_chat_client():
    if LLM_PROVIDER in ("claude", "anthropic"):
        from .anthropic_client import AnthropicChatClient

        # Sin api_key explícita el SDK usa ANTHROPIC_API_KEY del entorno.
        return AnthropicChatClient(model=os.getenv("ANTHROPIC_MODEL"))

    from agent_framework.openai import OpenAIChatClient, OpenAIChatCompletionClient

    if LLM_PROVIDER in ("github_models", "github", "copilot"):
        # GitHub Models solo soporta Chat Completions (no la Responses API),
        # por eso se usa OpenAIChatCompletionClient y no OpenAIChatClient.
        token = os.getenv("GITHUB_TOKEN") or os.environ["GITHUB_MODELS_TOKEN"]
        return OpenAIChatCompletionClient(
            model=os.getenv("GITHUB_MODELS_MODEL", "openai/gpt-4.1"),
            api_key=token,
            base_url=GITHUB_MODELS_BASE_URL,
        )
    if LLM_PROVIDER == "azure_openai":
        return OpenAIChatClient(
            model=os.environ["AZURE_OPENAI_CHAT_DEPLOYMENT_NAME"],
            api_key=os.environ["AZURE_OPENAI_API_KEY"],
            azure_endpoint=os.environ["AZURE_OPENAI_ENDPOINT"],
            api_version=os.getenv("AZURE_OPENAI_API_VERSION"),
        )
    if LLM_PROVIDER == "openai_compatible":
        # La mayoría de endpoints compatibles (Ollama, gateways) solo
        # implementan Chat Completions.
        return OpenAIChatCompletionClient(
            model=os.environ["OPENAI_CHAT_MODEL_ID"],
            api_key=os.getenv("OPENAI_API_KEY", "no-key"),
            base_url=os.environ["OPENAI_BASE_URL"],
        )
    if LLM_PROVIDER == "openai":
        return OpenAIChatClient(
            model=os.environ["OPENAI_CHAT_MODEL_ID"],
            api_key=os.environ["OPENAI_API_KEY"],
        )
    raise ValueError(
        f"LLM_PROVIDER desconocido: {LLM_PROVIDER!r}. "
        "Usa claude, github_models, openai, azure_openai u openai_compatible."
    )
