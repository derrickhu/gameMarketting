"""LLM 统一适配层 - 基于 OpenAI 兼容接口封装"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Generator

from openai import OpenAI


@dataclass
class TokenUsage:
    """Token 用量追踪"""

    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    call_count: int = 0

    def update(self, usage) -> None:
        if usage is None:
            return
        self.prompt_tokens += usage.prompt_tokens or 0
        self.completion_tokens += usage.completion_tokens or 0
        self.total_tokens += usage.total_tokens or 0
        self.call_count += 1

    def summary(self) -> str:
        return (
            f"调用 {self.call_count} 次 | "
            f"输入 {self.prompt_tokens} tokens | "
            f"输出 {self.completion_tokens} tokens | "
            f"合计 {self.total_tokens} tokens"
        )


@dataclass
class LLMClient:
    """OpenAI 兼容的大模型客户端

    支持 DeepSeek / 通义千问 / 智谱 GLM 等任意兼容平台，
    通过 base_url + api_key + model 切换。
    """

    base_url: str = "https://api.deepseek.com"
    api_key: str = "your-api-key-here"
    model: str = "deepseek-chat"
    temperature: float = 0.7
    max_tokens: int = 4096
    max_retries: int = 3
    retry_delay: float = 2.0

    _client: OpenAI = field(init=False, repr=False)
    usage: TokenUsage = field(default_factory=TokenUsage, init=False)

    def __post_init__(self) -> None:
        self._client = OpenAI(
            base_url=self.base_url,
            api_key=self.api_key,
        )

    @classmethod
    def from_config(cls, config: dict) -> LLMClient:
        """从 config.yaml 的 llm 段构造"""
        return cls(
            base_url=config.get("base_url", "https://api.deepseek.com"),
            api_key=config.get("api_key", "your-api-key-here"),
            model=config.get("model", "deepseek-chat"),
            temperature=config.get("temperature", 0.7),
            max_tokens=config.get("max_tokens", 4096),
        )

    def chat(
        self,
        prompt: str,
        system: str = "",
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> str:
        """单轮对话，返回完整文本"""
        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})

        for attempt in range(1, self.max_retries + 1):
            try:
                resp = self._client.chat.completions.create(
                    model=self.model,
                    messages=messages,
                    temperature=temperature or self.temperature,
                    max_tokens=max_tokens or self.max_tokens,
                )
                self.usage.update(resp.usage)
                return resp.choices[0].message.content or ""
            except Exception as e:
                if attempt == self.max_retries:
                    raise RuntimeError(
                        f"LLM 调用失败（已重试 {self.max_retries} 次）: {e}"
                    ) from e
                time.sleep(self.retry_delay * attempt)
        return ""

    def chat_stream(
        self,
        prompt: str,
        system: str = "",
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> Generator[str, None, None]:
        """流式对话，逐段 yield 文本"""
        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})

        for attempt in range(1, self.max_retries + 1):
            try:
                stream = self._client.chat.completions.create(
                    model=self.model,
                    messages=messages,
                    temperature=temperature or self.temperature,
                    max_tokens=max_tokens or self.max_tokens,
                    stream=True,
                )
                for chunk in stream:
                    delta = chunk.choices[0].delta
                    if delta.content:
                        yield delta.content
                return
            except Exception as e:
                if attempt == self.max_retries:
                    raise RuntimeError(
                        f"LLM 流式调用失败（已重试 {self.max_retries} 次）: {e}"
                    ) from e
                time.sleep(self.retry_delay * attempt)
