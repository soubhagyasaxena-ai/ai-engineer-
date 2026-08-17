
import asyncio
import os
from abc import ABC, abstractmethod
from typing import Optional


class LLMError(Exception):
    def __init__(self, status_code: int, message: str):
        self.status_code = status_code
        super().__init__(message)


class BaseLLMProvider(ABC):
    name: str

    @abstractmethod
    async def extract(self, prompt: str) -> dict:
        ...


class GeminiProvider(BaseLLMProvider):
    name = "gemini-flash"

    def __init__(self, api_key: Optional[str] = None, model: str = "gemini-1.5-flash"):
        self.api_key = api_key or os.getenv("GEMINI_API_KEY")
        self.model = model

    async def extract(self, prompt: str) -> dict:
        if not self.api_key:
            raise LLMError(401, "GEMINI_API_KEY not set")
        import aiohttp
        url = (f"https://generativelanguage.googleapis.com/v1beta/models/"
               f"{self.model}:generateContent?key={self.api_key}")
        payload = {"contents": [{"parts": [{"text": prompt}]}]}
        async with aiohttp.ClientSession() as session:
            async with session.post(url, json=payload) as resp:
                if resp.status == 429:
                    raise LLMError(429, "Gemini rate limited")
                if resp.status == 413:
                    raise LLMError(413, "Gemini payload too large")
                resp.raise_for_status()
                data = await resp.json()
                text = data["candidates"][0]["content"]["parts"][0]["text"]
                return {"raw_text": text}


class GroqProvider(BaseLLMProvider):
    name = "groq-llama3"

    def __init__(self, api_key: Optional[str] = None, model: str = "llama3-70b-8192"):
        self.api_key = api_key or os.getenv("GROQ_API_KEY")
        self.model = model

    async def extract(self, prompt: str) -> dict:
        if not self.api_key:
            raise LLMError(401, "GROQ_API_KEY not set")
        import aiohttp
        url = "https://api.groq.com/openai/v1/chat/completions"
        headers = {"Authorization": f"Bearer {self.api_key}"}
        payload = {"model": self.model, "messages": [{"role": "user", "content": prompt}]}
        async with aiohttp.ClientSession() as session:
            async with session.post(url, json=payload, headers=headers) as resp:
                if resp.status == 429:
                    raise LLMError(429, "Groq rate limited")
                if resp.status == 413:
                    raise LLMError(413, "Groq payload too large")
                resp.raise_for_status()
                data = await resp.json()
                return {"raw_text": data["choices"][0]["message"]["content"]}


class DeepSeekProvider(BaseLLMProvider):
    name = "deepseek"

    def __init__(self, api_key: Optional[str] = None, model: str = "deepseek-chat"):
        self.api_key = api_key or os.getenv("DEEPSEEK_API_KEY")
        self.model = model

    async def extract(self, prompt: str) -> dict:
        if not self.api_key:
            raise LLMError(401, "DEEPSEEK_API_KEY not set")
        import aiohttp
        url = "https://api.deepseek.com/chat/completions"
        headers = {"Authorization": f"Bearer {self.api_key}"}
        payload = {"model": self.model, "messages": [{"role": "user", "content": prompt}]}
        async with aiohttp.ClientSession() as session:
            async with session.post(url, json=payload, headers=headers) as resp:
                if resp.status == 429:
                    raise LLMError(429, "DeepSeek rate limited")
                if resp.status == 413:
                    raise LLMError(413, "DeepSeek payload too large")
                resp.raise_for_status()
                data = await resp.json()
                return {"raw_text": data["choices"][0]["message"]["content"]}


class MockProvider(BaseLLMProvider):
    """Deterministic offline stand-in. Fails with `fail_code` for the first
    `fail_times` calls, then succeeds -- lets us script exactly the scenario
    the assignment describes (Gemini keeps 429ing -> Groq succeeds)."""

    def __init__(self, name: str, fail_times: int = 0, fail_code: int = 429,
                 canned_response: str = '{"entityName": "Demo Entity", "employeeCount": 42}'):
        self.name = name
        self.fail_times = fail_times
        self.fail_code = fail_code
        self.canned_response = canned_response
        self.calls = 0

    async def extract(self, prompt: str) -> dict:
        self.calls += 1
        await asyncio.sleep(0.05)  # simulate network latency
        if self.calls <= self.fail_times:
            raise LLMError(self.fail_code, f"{self.name} simulated {self.fail_code}")
        return {"raw_text": self.canned_response}
