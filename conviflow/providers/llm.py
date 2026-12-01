# Developed By Ernest Manamela
"""Provider-agnostic OpenAI-compatible chat completion client."""

from __future__ import annotations

import json
from dataclasses import dataclass

from ..config import LLMConfig, require_env
from ..errors import ProviderError
from ..http import HttpClient, UrllibHttpClient, json_response


@dataclass(frozen=True)
class ChatMessage:
    role: str
    content: str


class OpenAICompatibleLLM:
    """Minimal chat-completions client for any OpenAI-compatible endpoint."""

    def __init__(self, config: LLMConfig, client: HttpClient | None = None) -> None:
        self.config = config
        self.client = client or UrllibHttpClient(max_response_bytes=4 * 1024 * 1024)
        require_env(config.api_key_env)

    def complete(self, messages: list[ChatMessage]) -> str:
        if not messages:
            raise ProviderError("At least one chat message is required")
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {require_env(self.config.api_key_env)}",
        }
        payload = {
            "model": self.config.model,
            "messages": [{"role": item.role, "content": item.content} for item in messages],
            "temperature": self.config.temperature,
            "max_tokens": self.config.max_tokens,
        }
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
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, str) or not content.strip():
            raise ProviderError("LLM response did not include assistant text")
        return content.strip()


__all__ = ["ChatMessage", "OpenAICompatibleLLM"]
