"""LM Studio OpenAI 兼容接口客户端。"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

import requests


class OpenAICompatibleClient:
    """一个轻量的 OpenAI 兼容客户端。

    这个类专门用于请求本地 LM Studio。
    上层代码只需要把 `messages` 传进来，
    不需要关心 HTTP 细节。
    """

    def __init__(
        self,
        base_url: str,
        timeout_seconds: int = 120,
        api_key: str = "EMPTY",
        sampling_config: Optional[Dict[str, Any]] = None,
        max_tokens: int = 1600,
        seed: int = 20260410,
        payload_variant_labels: Optional[Dict[str, str]] = None,
        session: Optional[requests.Session] = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds
        self.api_key = api_key
        self.sampling_config = dict(sampling_config or {})
        self.max_tokens = max_tokens
        self.seed = seed
        self.payload_variant_labels = dict(payload_variant_labels or {})
        self.last_payload_variant = ""
        self.session = session or requests.Session()

    def chat_completion(self, messages: List[Dict[str, str]], model: str) -> str:
        """发起一次对话请求，并只返回模型文本内容。"""

        url = f"{self.base_url}/chat/completions"
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.api_key}",
        }
        errors: List[str] = []

        for variant_name, payload in self._build_payload_variants(messages=messages, model=model):
            try:
                response = self.session.post(
                    url,
                    json=payload,
                    headers=headers,
                    timeout=self.timeout_seconds,
                )
                response.raise_for_status()
            except requests.RequestException as exc:
                label = self.payload_variant_labels.get(variant_name, variant_name)
                errors.append(f"{label} 失败: {exc}")
                continue

            try:
                response_json = response.json()
            except ValueError as exc:
                label = self.payload_variant_labels.get(variant_name, variant_name)
                errors.append(f"{label} 返回的内容不是合法 JSON: {response.text}")
                if variant_name != "compat_minimal":
                    continue
                raise RuntimeError(f"LM Studio 返回的内容不是合法 JSON: {response.text}") from exc

            try:
                message_content = response_json["choices"][0]["message"]["content"]
            except (KeyError, IndexError, TypeError) as exc:
                label = self.payload_variant_labels.get(variant_name, variant_name)
                errors.append(f"{label} 响应结构不符合预期: {response_json}")
                if variant_name != "compat_minimal":
                    continue
                raise RuntimeError(f"LM Studio 响应结构不符合预期: {response_json}") from exc

            self.last_payload_variant = variant_name
            return self._normalize_message_content(message_content)

        raise RuntimeError("请求 LM Studio 失败，已尝试全部 payload 方案。详情: " + " | ".join(errors))

    def _build_payload_variants(self, messages: List[Dict[str, str]], model: str) -> List[Tuple[str, Dict[str, Any]]]:
        """构造两套 payload。

        第一套更完整，包含 `response_format=json_object`；
        第二套更保守，用于兼容一些较挑剔的本地服务端实现。
        """

        default_payload: Dict[str, Any] = {
            "model": model,
            "messages": messages,
            "stream": False,
            "temperature": self.sampling_config.get("temperature", 0.1),
            "top_p": self.sampling_config.get("top_p", 0.85),
            "presence_penalty": self.sampling_config.get("presence_penalty", 0.0),
            "max_tokens": self.max_tokens,
            "seed": self.seed,
            "response_format": {"type": "json_object"},
        }

        if "top_k" in self.sampling_config:
            default_payload["top_k"] = self.sampling_config["top_k"]
        if "repeat_penalty" in self.sampling_config:
            default_payload["repeat_penalty"] = self.sampling_config["repeat_penalty"]

        compat_minimal: Dict[str, Any] = {
            "model": model,
            "messages": messages,
            "stream": False,
            "temperature": self.sampling_config.get("temperature", 0.1),
            "top_p": self.sampling_config.get("top_p", 0.85),
            "max_tokens": self.max_tokens,
            "seed": self.seed,
        }

        return [
            ("default_payload", default_payload),
            ("compat_minimal", compat_minimal),
        ]

    @staticmethod
    def _normalize_message_content(content: object) -> str:
        """把接口返回的 content 统一为字符串。"""

        if isinstance(content, str):
            return content

        if isinstance(content, list):
            text_parts = []
            for item in content:
                if isinstance(item, dict) and item.get("type") == "text":
                    text_parts.append(str(item.get("text", "")))
                else:
                    text_parts.append(str(item))
            return "".join(text_parts)

        return str(content)
