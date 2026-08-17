
import asyncio
import logging
import random
from typing import List

from src.llm.providers import BaseLLMProvider, LLMError

logger = logging.getLogger("llm_extractor")


# ---------------------------------------------------------------- chunking --
def estimate_tokens(text: str) -> int:
    """Rough heuristic (~4 chars/token for English). Good enough to stay
    safely under a context limit; swap for a real tokenizer (tiktoken /
    the provider's own counting endpoint) once this is live."""
    return max(1, len(text) // 4)


def chunk_text(text: str, max_tokens: int = 3000) -> List[str]:
    """Paragraph-aware chunking -- never just text[:N], which can slice a
    sentence (or the one paragraph with the fact you need) in half.
    Keeps whole paragraphs together and starts a new chunk only when the
    current one would exceed the budget."""
    max_chars = max_tokens * 4
    if len(text) <= max_chars:
        return [text]

    paragraphs = [p for p in text.split("\n\n") if p.strip()]
    chunks, current = [], ""
    for p in paragraphs:
        candidate = f"{current}\n\n{p}" if current else p
        if len(candidate) > max_chars and current:
            chunks.append(current)
            current = p
        else:
            current = candidate
    if current:
        chunks.append(current)
    return chunks


# --------------------------------------------------------- backoff + retry --
async def with_backoff_retry(
    provider: BaseLLMProvider, prompt: str, max_retries: int = 3, base_delay: float = 1.0
) -> dict:
    """Retries ONE provider on 429 with exponential backoff + jitter.
    Any other error (401, 413, network) is not retried here -- it's the
    fallback chain's job to move to the next provider for those."""
    last_error: LLMError | None = None
    for attempt in range(max_retries):
        try:
            return await provider.extract(prompt)
        except LLMError as exc:
            if exc.status_code != 429:
                raise
            last_error = exc
            if attempt == max_retries - 1:
                break
            delay = base_delay * (2 ** attempt) + random.uniform(0, 1)  # jitter spreads workers out
            logger.info("%s -> 429, backing off %.2fs (attempt %d/%d)",
                        provider.name, delay, attempt + 1, max_retries)
            await asyncio.sleep(delay)
    raise last_error


# ------------------------------------------------------------- fallback chain --
async def extract_with_fallback(
    providers: List[BaseLLMProvider], prompt: str, max_retries_per_provider: int = 2
) -> dict:
    """Gemini -> Groq -> DeepSeek. Each provider gets its own retry budget;
    once that's exhausted we move on rather than stall the whole pipeline
    on one flaky provider."""
    last_error: Exception | None = None
    for provider in providers:
        try:
            result = await with_backoff_retry(provider, prompt, max_retries=max_retries_per_provider)
            result["provider_used"] = provider.name
            return result
        except LLMError as exc:
            logger.warning("%s failed (%s) -- falling back", provider.name, exc.status_code)
            last_error = exc
            continue
    raise last_error or RuntimeError("all providers exhausted")
