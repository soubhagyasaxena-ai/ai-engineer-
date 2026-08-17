
import asyncio
import logging
import random
from typing import Any, Optional

try:
  
  import aiohttp
except ImportError:
    raise ImportError("aiohttp is required. Install it with:  ")
logger = logging.getLogger("async_fetcher")


class Fetcher:
    def __init__(self, concurrency: int = 5, max_retries: int = 3, timeout_s: int = 15):
        self.semaphore = asyncio.Semaphore(concurrency)
        self.max_retries = max_retries
        self.timeout = aiohttp.ClientTimeout(total=timeout_s)

    async def fetch_json(
        self, session: aiohttp.ClientSession, url: str, headers: Optional[dict] = None
    ) -> dict[str, Any]:
        async with self.semaphore:
            for attempt in range(self.max_retries):
                try:
                    async with session.get(url, headers=headers, timeout=self.timeout) as resp:
                        if resp.status == 429:
                            delay = (2 ** attempt) + random.uniform(0, 1)  # exp backoff + jitter
                            logger.info("429 on %s -- backing off %.2fs (attempt %d/%d)",
                                        url, delay, attempt + 1, self.max_retries)
                            await asyncio.sleep(delay)
                            continue
                        if resp.status == 404:
                            return {"url": url, "ok": False, "error": "404 not found"}
                        resp.raise_for_status()
                        data = await resp.json()
                        return {"url": url, "ok": True, "data": data}
                except aiohttp.ClientError as exc:
                    if attempt == self.max_retries - 1:
                        return {"url": url, "ok": False, "error": str(exc)}
                    delay = (2 ** attempt) + random.uniform(0, 1)
                    await asyncio.sleep(delay)
            return {"url": url, "ok": False, "error": "max retries exceeded (429)"}

    async def fetch_many(self, urls: list[str], headers: Optional[dict] = None) -> list[dict]:
        async with aiohttp.ClientSession() as session:
            tasks = [self.fetch_json(session, u, headers) for u in urls]
            return await asyncio.gather(*tasks)
