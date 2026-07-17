"""Cliente de chat de Anthropic (Claude) para Microsoft Agent Framework.

MAF no trae integración oficial con Anthropic, así que este módulo implementa
`BaseChatClient` envolviendo el SDK oficial `anthropic`. Soporta tool use
(function calling), adaptive thinking con replay exacto de los bloques de
razonamiento, y streaming.
"""

import json
import os
from collections.abc import AsyncIterable, Mapping, Sequence
from typing import Any

from agent_framework import (
    BaseChatClient,
    ChatResponse,
    ChatResponseUpdate,
    Content,
    FunctionInvocationLayer,
    FunctionTool,
    Message,
    ResponseStream,
    UsageDetails,
    normalize_tools,
)
from anthropic import AsyncAnthropic

DEFAULT_MODEL = "claude-opus-4-8"
DEFAULT_MAX_TOKENS = 16_000

_FINISH_REASON = {
    "end_turn": "stop",
    "stop_sequence": "stop",
    "max_tokens": "length",
    "tool_use": "tool_calls",
    "refusal": "content_filter",
}

# Bloques de Anthropic que se reenvían tal cual (replay exacto) cuando vuelven
# en el historial. Imprescindible para los bloques thinking con firma.
_REPLAYABLE_BLOCK_TYPES = {"text", "thinking", "redacted_thinking", "tool_use"}


class AnthropicChatClient(FunctionInvocationLayer, BaseChatClient):
    """Chat client de MAF respaldado por la Claude API (SDK oficial).

    Hereda FunctionInvocationLayer (igual que los clientes OpenAI de MAF) para
    que el framework ejecute automáticamente el ciclo de tool calling.
    """

    def __init__(
        self,
        model: str | None = None,
        *,
        api_key: str | None = None,
        max_tokens: int = DEFAULT_MAX_TOKENS,
        adaptive_thinking: bool = True,
        **kwargs: Any,
    ) -> None:
        super().__init__(**kwargs)
        self.model = model or os.getenv("ANTHROPIC_MODEL", DEFAULT_MODEL)
        self.max_tokens = max_tokens
        self.adaptive_thinking = adaptive_thinking
        # Sin api_key explícita, el SDK resuelve credenciales del entorno
        # (ANTHROPIC_API_KEY, ANTHROPIC_AUTH_TOKEN o perfil de `ant auth login`).
        self._client = AsyncAnthropic(api_key=api_key) if api_key else AsyncAnthropic()

    # ── conversión MAF → Anthropic ────────────────────────────────────────────

    def _build_request(
        self, messages: Sequence[Message], options: Mapping[str, Any]
    ) -> dict[str, Any]:
        system_parts: list[str] = []
        if instructions := options.get("instructions"):
            system_parts.append(str(instructions))

        converted: list[dict[str, Any]] = []
        for message in messages:
            role = str(message.role)
            if role == "system":
                system_parts.extend(
                    c.text for c in message.contents if c.type == "text" and c.text
                )
                continue
            blocks = (
                self._assistant_blocks(message)
                if role == "assistant"
                else self._user_blocks(message)
            )
            if not blocks:
                continue
            target_role = "assistant" if role == "assistant" else "user"
            # La API exige roles alternados: fusionar consecutivos iguales.
            if converted and converted[-1]["role"] == target_role:
                converted[-1]["content"].extend(blocks)
            else:
                converted.append({"role": target_role, "content": blocks})

        request: dict[str, Any] = {
            "model": options.get("model") or self.model,
            "max_tokens": options.get("max_tokens") or self.max_tokens,
            "messages": converted,
        }
        if system_parts:
            request["system"] = "\n\n".join(system_parts)
        if tools := self._tools_param(options.get("tools")):
            request["tools"] = tools
        if self.adaptive_thinking:
            request["thinking"] = {"type": "adaptive"}
        return request

    @staticmethod
    def _replay_block(content: Content) -> dict[str, Any] | None:
        raw = content.raw_representation
        if raw is not None and getattr(raw, "type", None) in _REPLAYABLE_BLOCK_TYPES:
            try:
                return raw.model_dump(exclude_none=True)
            except AttributeError:
                pass
        return None

    def _assistant_blocks(self, message: Message) -> list[dict[str, Any]]:
        blocks: list[dict[str, Any]] = []
        for content in message.contents:
            if replay := self._replay_block(content):
                blocks.append(replay)
            elif content.type == "text" and content.text:
                blocks.append({"type": "text", "text": content.text})
            elif content.type == "function_call":
                arguments = content.arguments
                if isinstance(arguments, str):
                    arguments = json.loads(arguments) if arguments.strip() else {}
                blocks.append(
                    {
                        "type": "tool_use",
                        "id": content.call_id,
                        "name": content.name,
                        "input": dict(arguments or {}),
                    }
                )
            # text_reasoning sin raw block no se puede reenviar: se omite.
        return blocks

    @staticmethod
    def _user_blocks(message: Message) -> list[dict[str, Any]]:
        blocks: list[dict[str, Any]] = []
        for content in message.contents:
            if content.type == "text" and content.text:
                blocks.append({"type": "text", "text": content.text})
            elif content.type == "function_result":
                result = content.result
                if not isinstance(result, str):
                    result = json.dumps(result, ensure_ascii=False, default=str)
                if content.exception:
                    result = f"ERROR: {content.exception}\n{result or ''}"
                blocks.append(
                    {
                        "type": "tool_result",
                        "tool_use_id": content.call_id,
                        "content": result or "(sin salida)",
                        "is_error": bool(content.exception),
                    }
                )
        return blocks

    @staticmethod
    def _tools_param(tools: Any) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = []
        for tool in normalize_tools(tools) or []:
            if isinstance(tool, FunctionTool):
                result.append(
                    {
                        "name": tool.name,
                        "description": tool.description or "",
                        "input_schema": tool.parameters(),
                    }
                )
            elif isinstance(tool, Mapping):
                result.append(dict(tool))
        return result

    # ── conversión Anthropic → MAF ────────────────────────────────────────────

    def _to_chat_response(self, msg: Any) -> ChatResponse:
        contents: list[Content] = []
        for block in msg.content:
            if block.type == "text":
                contents.append(Content.from_text(block.text, raw_representation=block))
            elif block.type in ("thinking", "redacted_thinking"):
                contents.append(
                    Content.from_text_reasoning(
                        text=getattr(block, "thinking", "") or "",
                        raw_representation=block,
                    )
                )
            elif block.type == "tool_use":
                contents.append(
                    Content.from_function_call(
                        block.id,
                        block.name,
                        arguments=dict(block.input or {}),
                        raw_representation=block,
                    )
                )
        if msg.stop_reason == "refusal":
            contents.append(
                Content.from_error(
                    message="La solicitud fue rechazada por los clasificadores de seguridad de Claude.",
                    error_code="refusal",
                )
            )
        usage = UsageDetails(
            input_token_count=msg.usage.input_tokens,
            output_token_count=msg.usage.output_tokens,
            total_token_count=msg.usage.input_tokens + msg.usage.output_tokens,
        )
        return ChatResponse(
            messages=Message(role="assistant", contents=contents),
            response_id=msg.id,
            model=msg.model,
            finish_reason=_FINISH_REASON.get(msg.stop_reason or "end_turn", "stop"),
            usage_details=usage,
            raw_representation=msg,
        )

    # ── contrato BaseChatClient ───────────────────────────────────────────────

    def _inner_get_response(
        self,
        *,
        messages: Sequence[Message],
        options: Mapping[str, Any],
        stream: bool = False,
        **kwargs: Any,
    ):
        request = self._build_request(messages, options)
        if not stream:
            return self._respond(request)

        captured: dict[str, Any] = {}

        async def _updates() -> AsyncIterable[ChatResponseUpdate]:
            async with self._client.messages.stream(**request) as s:
                async for event in s:
                    if (
                        event.type == "content_block_delta"
                        and event.delta.type == "text_delta"
                    ):
                        yield ChatResponseUpdate(
                            contents=[Content.from_text(event.delta.text)],
                            role="assistant",
                            model=request["model"],
                        )
                final = await s.get_final_message()
            captured["final"] = final
            tool_calls = [
                Content.from_function_call(
                    b.id, b.name, arguments=dict(b.input or {}), raw_representation=b
                )
                for b in final.content
                if b.type == "tool_use"
            ]
            if tool_calls:
                yield ChatResponseUpdate(
                    contents=tool_calls, role="assistant", model=final.model
                )

        def _finalize(_updates_seen: Sequence[ChatResponseUpdate]) -> ChatResponse:
            if "final" not in captured:
                return ChatResponse(
                    messages=Message(role="assistant", contents=[]),
                    finish_reason="stop",
                )
            return self._to_chat_response(captured["final"])

        return ResponseStream(_updates(), finalizer=_finalize)

    async def _respond(self, request: dict[str, Any]) -> ChatResponse:
        # Streaming interno + mensaje final: evita timeouts HTTP con salidas largas.
        async with self._client.messages.stream(**request) as s:
            final = await s.get_final_message()
        return self._to_chat_response(final)
