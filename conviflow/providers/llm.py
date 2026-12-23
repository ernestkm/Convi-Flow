# Developed By Ernest Manamela
"""Provider-agnostic OpenAI-compatible chat completion client."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from ..config import LLMConfig, require_env
from ..errors import ProviderError
from ..http import HttpClient, UrllibHttpClient, json_response


@dataclass(frozen=True)
class ToolCall:
    """One function call requested by the model."""

    id: str
    name: str
    arguments: dict[str, Any]


@dataclass(frozen=True)
class ChatMessage:
    role: str
    content: str
    tool_calls: tuple[ToolCall, ...] = ()
    tool_call_id: str | None = None


@dataclass(frozen=True)
class LLMReply:
    """Assistant text plus any tool calls requested in the same turn."""

    content: str = ""
    tool_calls: tuple[ToolCall, ...] = ()


class OpenAICompatibleLLM:
    """Minimal chat-completions client for any OpenAI-compatible endpoint."""

    def __init__(self, config: LLMConfig, client: HttpClient | None = None) -> None:
        self.config = config
        self.client = client or UrllibHttpClient(max_response_bytes=4 * 1024 * 1024)
        require_env(config.api_key_env)

    def complete(self, messages: list[ChatMessage]) -> str:
        reply = self._chat(messages, None)
        if not reply.content:
            raise ProviderError("LLM response did not include assistant text")
        return reply.content

    def complete_with_tools(
        self,
        messages: list[ChatMessage],
        tools: list[dict[str, Any]],
    ) -> LLMReply:
        """Ask the model for a reply that may include bounded tool calls."""
        if not tools:
            raise ProviderError("At least one tool definition is required")
        return self._chat(messages, tools)

    def _chat(
        self,
        messages: list[ChatMessage],
        tools: list[dict[str, Any]] | None,
    ) -> LLMReply:
        if not messages:
            raise ProviderError("At least one chat message is required")
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {require_env(self.config.api_key_env)}",
        }
        payload: dict[str, Any] = {
            "model": self.config.model,
            "messages": [self._message_payload(message) for message in messages],
            "temperature": self.config.temperature,
            "max_tokens": self.config.max_tokens,
        }
        if tools is not None:
            payload["tools"] = tools
        url = f"{self.config.base_url.rstrip('/')}/chat/completions"
        response = self.client.request(
            "POST",
            url,
            headers=headers,
            body=json.dumps(payload).encode("utf-8"),
            timeout=self.config.request_timeout_sec,
        )
        data = json_response(response)
        choices = data.get("choices")
        if not isinstance(choices, list) or not choices:
            raise ProviderError("LLM response did not include any choices")
        message = choices[0].get("message") if isinstance(choices[0], dict) else None
        if not isinstance(message, dict):
            raise ProviderError("LLM response did not include an assistant message")
        content = message.get("content")
        if content is not None and not isinstance(content, str):
            raise ProviderError("LLM response assistant content must be text")
        tool_calls = self._parse_tool_calls(message.get("tool_calls"))
        text = content.strip() if isinstance(content, str) else ""
        if not text and not tool_calls:
            raise ProviderError(
                "LLM response did not include assistant text or tool calls"
            )
        return LLMReply(content=text, tool_calls=tool_calls)

    @staticmethod
    def _message_payload(message: ChatMessage) -> dict[str, Any]:
        payload: dict[str, Any] = {"role": message.role, "content": message.content}
        if message.tool_calls:
            payload["tool_calls"] = [
                {
                    "id": call.id,
                    "type": "function",
                    "function": {
                        "name": call.name,
                        "arguments": json.dumps(call.arguments, sort_keys=True),
                    },
                }
                for call in message.tool_calls
            ]
        if message.tool_call_id is not None:
            payload["tool_call_id"] = message.tool_call_id
        return payload

    @staticmethod
    def _parse_tool_calls(raw: Any) -> tuple[ToolCall, ...]:
        if raw is None:
            return ()
        if not isinstance(raw, list):
            raise ProviderError("LLM response tool_calls must be a list")
        calls: list[ToolCall] = []
        for item in raw:
            if not isinstance(item, dict):
                raise ProviderError("LLM response included a malformed tool call")
            call_id = item.get("id")
            function = item.get("function")
            name = function.get("name") if isinstance(function, dict) else None
            arguments = function.get("arguments") if isinstance(function, dict) else None
            if not isinstance(call_id, str) or not call_id:
                raise ProviderError("LLM response included a malformed tool call")
            if not isinstance(name, str) or not name:
                raise ProviderError("LLM response included a malformed tool call")
            if arguments is None:
                arguments = "{}"
            if not isinstance(arguments, str):
                raise ProviderError("LLM tool arguments must be a JSON string")
            try:
                parsed = json.loads(arguments)
            except json.JSONDecodeError as exc:
                raise ProviderError("LLM tool arguments were not valid JSON") from exc
            if not isinstance(parsed, dict):
                raise ProviderError("LLM tool arguments must be a JSON object")
            calls.append(ToolCall(id=call_id, name=name, arguments=parsed))
        return tuple(calls)


__all__ = ["ChatMessage", "LLMReply", "OpenAICompatibleLLM", "ToolCall"]
