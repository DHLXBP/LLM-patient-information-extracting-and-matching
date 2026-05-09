"""LM Studio OpenAI 兼容客户端。"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

import requests


class OpenAICompatibleClient:
    def __init__(
        self,
        base_url: str,
        timeout_seconds: int = 180,
        api_key: str = "EMPTY",
        max_tokens: int = 2200,
        seed: int = 20260426,
        session: Optional[requests.Session] = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds
        self.api_key = api_key
        self.max_tokens = max_tokens
        self.seed = seed
        self.session = session or requests.Session()

    def chat_completion(
        self,
        messages: List[Dict[str, str]],
        model: str,
        max_tokens: Optional[int] = None,
    ) -> str:
        url = f"{self.base_url}/chat/completions"
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.api_key}",
        }
        errors: List[str] = []

        for payload in self._build_payloads(messages=messages, model=model, max_tokens=max_tokens):
            try:
                response = self.session.post(url, json=payload, headers=headers, timeout=self.timeout_seconds)
                response.raise_for_status()
                body = response.json()
                return self._normalize_message_content(body["choices"][0]["message"]["content"])
            except Exception as exc:  # noqa: BLE001
                errors.append(str(exc))

        raise RuntimeError("请求 LM Studio 失败: " + " | ".join(errors))

    def _build_payloads(
        self,
        messages: List[Dict[str, str]],
        model: str,
        max_tokens: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        request_max_tokens = max_tokens or self.max_tokens
        return [
            {
                "model": model,
                "messages": messages,
                "stream": False,
                "temperature": 0.0,
                "top_p": 0.8,
                "max_tokens": request_max_tokens,
                "seed": self.seed,
                "response_format": {"type": "json_object"},
            },
            {
                "model": model,
                "messages": messages,
                "stream": False,
                "temperature": 0.0,
                "top_p": 0.8,
                "max_tokens": request_max_tokens,
                "seed": self.seed,
            },
        ]

    @staticmethod
    def _normalize_message_content(content: object) -> str:
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            texts = []
            for item in content:
                if isinstance(item, dict) and item.get("type") == "text":
                    texts.append(str(item.get("text", "")))
                else:
                    texts.append(str(item))
            return "".join(texts)
        return str(content)
