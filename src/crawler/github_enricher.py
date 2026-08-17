
import os
import time
from typing import Optional

import aiohttp

from src.crawler.async_fetcher import Fetcher


def _headers() -> dict:
    headers = {"Accept": "application/vnd.github+json"}
    token = os.getenv("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


async def _get_repo(session: aiohttp.ClientSession, owner_repo: str) -> dict:
    url = f"https://api.github.com/repos/{owner_repo}"
    async with session.get(url, headers=_headers()) as resp:
        if resp.status == 403 and resp.headers.get("x-ratelimit-remaining") == "0":
            reset_at = int(resp.headers.get("x-ratelimit-reset", 0))
            wait_s = max(0, reset_at - time.time())
            return {"owner_repo": owner_repo, "stars": None,
                    "error": f"github rate limit exhausted, resets in {wait_s / 60:.0f} min"
                             f"{' -- set GITHUB_TOKEN to avoid this' if not os.getenv('GITHUB_TOKEN') else ''}"}
        if resp.status == 404:
            return {"owner_repo": owner_repo, "stars": None, "error": "404 not found"}
        resp.raise_for_status()
        data = await resp.json()
        return {
            "owner_repo": owner_repo,
            "stars": data.get("stargazers_count"),
            "description": data.get("description"),
            "html_url": data.get("html_url"),
        }


async def enrich_all(owner_repos: list[str], concurrency: int = 5) -> list[dict]:
    """Concurrent fetch across many repos -- the 'worker pool' in action
    against a real API, not a simulation. Bounded by a semaphore so this
    scales to hundreds of repos by raising `concurrency`, same as Phase I
    asks for -- no other code changes needed."""
    semaphore = Fetcher(concurrency=concurrency).semaphore

    async def bounded(session, owner_repo):
        async with semaphore:
            return await _get_repo(session, owner_repo)

    async with aiohttp.ClientSession() as session:
        import asyncio
        return await asyncio.gather(*(bounded(session, r) for r in owner_repos))
