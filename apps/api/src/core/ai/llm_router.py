import logging
from collections.abc import AsyncGenerator
from dataclasses import dataclass

import anthropic
import tiktoken
from openai import AsyncOpenAI

from src.config.settings import settings

logger = logging.getLogger(__name__)


@dataclass
class LLMMessage:
    role: str
    content: str


class TokenBudget:
    """Manage context window allocation."""

    BUDGETS = {
        "retrieved_code": 0.40,
        "graph_summary": 0.10,
        "conversation": 0.25,
        "system_memory": 0.15,
        "response_reserve": 0.10,
    }

    def __init__(self, max_tokens: int = 128000, model: str = "gpt-4o"):
        self.max_tokens = max_tokens
        self.model = model
        try:
            self.encoder = tiktoken.encoding_for_model(model)
        except KeyError:
            self.encoder = tiktoken.get_encoding("cl100k_base")

    def count(self, text: str) -> int:
        return len(self.encoder.encode(text))

    def truncate_to_budget(self, text: str, fraction: float) -> str:
        budget = int(self.max_tokens * fraction)
        tokens = self.encoder.encode(text)
        if len(tokens) <= budget:
            return text
        return self.encoder.decode(tokens[:budget])

    def allocate(self, sections: dict[str, str]) -> dict[str, str]:
        result = {}
        for key, content in sections.items():
            fraction = self.BUDGETS.get(key, 0.1)
            result[key] = self.truncate_to_budget(content, fraction)
        return result


class LLMRouter:
    """Route requests to OpenAI or Anthropic with fallback."""

    def __init__(self):
        self.openai = AsyncOpenAI(api_key=settings.openai_api_key) if settings.openai_api_key else None
        self.anthropic = anthropic.AsyncAnthropic(api_key=settings.anthropic_api_key) if settings.anthropic_api_key else None
        self.default_provider = settings.default_llm_provider
        self.default_model = settings.default_llm_model

    async def complete(
        self,
        messages: list[LLMMessage],
        system: str = "",
        provider: str | None = None,
        model: str | None = None,
        temperature: float = 0.2,
        max_tokens: int = 4096,
    ) -> str:
        provider = provider or self.default_provider
        model = model or self.default_model

        if provider == "openai" and self.openai:
            return await self._openai_complete(messages, system, model, temperature, max_tokens)
        if provider == "anthropic" and self.anthropic:
            return await self._anthropic_complete(messages, system, model, temperature, max_tokens)

        if self.openai:
            return await self._openai_complete(messages, system, settings.default_llm_model, temperature, max_tokens)
        if self.anthropic:
            return await self._anthropic_complete(messages, system, "claude-sonnet-4-20250514", temperature, max_tokens)

        raise RuntimeError("No LLM provider configured. Set OPENAI_API_KEY or ANTHROPIC_API_KEY.")

    async def stream(
        self,
        messages: list[LLMMessage],
        system: str = "",
        provider: str | None = None,
        model: str | None = None,
        temperature: float = 0.2,
        max_tokens: int = 4096,
    ) -> AsyncGenerator[str, None]:
        provider = provider or self.default_provider
        model = model or self.default_model

        if provider == "openai" and self.openai:
            async for token in self._openai_stream(messages, system, model, temperature, max_tokens):
                yield token
        elif provider == "anthropic" and self.anthropic:
            async for token in self._anthropic_stream(messages, system, model, temperature, max_tokens):
                yield token
        elif self.openai:
            async for token in self._openai_stream(messages, system, settings.default_llm_model, temperature, max_tokens):
                yield token
        else:
            raise RuntimeError("No LLM provider configured.")

    async def _openai_complete(self, messages, system, model, temperature, max_tokens) -> str:
        oai_messages = []
        if system:
            oai_messages.append({"role": "system", "content": system})
        oai_messages.extend({"role": m.role, "content": m.content} for m in messages)

        response = await self.openai.chat.completions.create(
            model=model,
            messages=oai_messages,
            temperature=temperature,
            max_tokens=max_tokens,
        )
        return response.choices[0].message.content or ""

    async def _anthropic_complete(self, messages, system, model, temperature, max_tokens) -> str:
        response = await self.anthropic.messages.create(
            model=model if model.startswith("claude") else "claude-sonnet-4-20250514",
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": m.role, "content": m.content} for m in messages if m.role != "system"],
            temperature=temperature,
        )
        return response.content[0].text

    async def _openai_stream(self, messages, system, model, temperature, max_tokens) -> AsyncGenerator[str, None]:
        oai_messages = []
        if system:
            oai_messages.append({"role": "system", "content": system})
        oai_messages.extend({"role": m.role, "content": m.content} for m in messages)

        stream = await self.openai.chat.completions.create(
            model=model,
            messages=oai_messages,
            temperature=temperature,
            max_tokens=max_tokens,
            stream=True,
        )
        async for chunk in stream:
            delta = chunk.choices[0].delta.content
            if delta:
                yield delta

    async def _anthropic_stream(self, messages, system, model, temperature, max_tokens) -> AsyncGenerator[str, None]:
        async with self.anthropic.messages.stream(
            model=model if model.startswith("claude") else "claude-sonnet-4-20250514",
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": m.role, "content": m.content} for m in messages if m.role != "system"],
            temperature=temperature,
        ) as stream:
            async for text in stream.text_stream:
                yield text
