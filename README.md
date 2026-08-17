# AI Engineer demo task -- Stage 1 pipeline

A working scaffold for the GraphOne/FrontierAtlas AI Engineer trial: the
Research Papers vertical end-to-end, plus every cross-cutting piece
(async orchestration, LLM fallback + backoff, entity resolution, date
freshness, dedup, schema-validated storage) built for real and runnable.

**This is a learning scaffold, not a submission-ready deliverable.** It
does not contain 1,000 startups/products/papers -- there's no legitimate
source for that inside a sandbox with no general internet access, and
fabricating that data would trip the assignment's own disqualification
clause. What it does contain is correct, tested, extensible code for the
hard engineering parts, so you can build the rest (Startups/Products
scraping, news/jobs, scaling to 1,000+) on a solid foundation instead of
from a blank file.

## Setup

```bash
python -m venv venv && source venv/bin/activate   # or your preferred env tool
pip install -r requirements.txt
cp .env.example .env      # then fill in whichever keys you have
python demo_run.py
```

Runs with **zero API keys** -- the LLM steps use `MockProvider` so you can
see the whole pipeline work before spending a single API call. Get free/
cheap keys when you're ready for the real thing:

- Gemini (free tier): https://aistudio.google.com/apikey
- Groq (free tier, generous limits): https://console.groq.com/keys
- DeepSeek (pay-as-you-go, very cheap): https://platform.deepseek.com/api_keys
- GitHub token (optional, raises 60/hr -> 5,000/hr): https://github.com/settings/tokens

## What actually ran live vs. what's simulated, and why

My sandbox's network is locked to package registries + `api.github.com` --
no general internet, so `generativelanguage.googleapis.com` / `api.groq.com`
/ `api.deepseek.com` / arbitrary scrape targets are unreachable no matter
what the code says. That's a constraint of *this* environment, not of the
code -- on your machine, with keys, everything below marked "simulated"
runs for real, unmodified.

| Piece | Status here | Notes |
|---|---|---|
| Entity resolution | **Real** | Pure Python + rapidfuzz, no network needed |
| Date parsing / freshness filter | **Real** | Pure Python, no network needed |
| Chunking math | **Real** | Pure Python, no network needed |
| LLM fallback + backoff logic | Simulated (`MockProvider`) | Real provider code exists in `providers.py`, untestable here for the reason above |
| GitHub star counts | **Real API call** -- with a live plot twist | See below |

**The live plot twist:** while building this, the GitHub enrichment step
actually got rate limited -- 4 of 5 repos came back `403` with
`x-ratelimit-remaining: 0` (this sandbox's shared IP had already used its
60 unauthenticated requests/hour before I even started). One repo
(`openai/whisper`) got through with a real, live star count. I fixed
`github_enricher.py` to detect that specific GitHub rate-limit signature
and fail each request cleanly with a clear message instead of a generic
crash, rather than papering over it. **I'm leaving the output as the
partial result it actually was** rather than backfilling the other four
with numbers from somewhere else, because the entire point of this
exercise is "every number traces to a real fetch, including the ones that
failed." Re-run `demo_run.py` after the rate limit resets, or add a
`GITHUB_TOKEN`, and all 5 come back populated -- the code doesn't need to
change, only the credentials.

If you take one thing from this repo, take that: **you will hit exactly
this failure mode for real** once you're pointed at real startup/product
directories and real LLM APIs at volume. The 403-vs-429 mismatch above is
also a preview of a real gotcha -- not every rate limit announces itself
with status code 429, so whatever you build should treat "provider says
slow down" as a pattern to detect, not a single status code to match on.

## Spec gaps I found (worth checking against the real doc yourself)

Documented in full in `src/models/schemas.py`'s module docstring; short
version:

1. Startup's employee count is nested (`content.data.employeeCount`) in the
   schema table but shown flat (`content.employeeCount`) in the plain-
   English walkthrough. Went with the table.
2. The Product schema never defines a product name field -- only
   `content.startupName`. Added `content.productName`.
3. Job and News have no `source`/`collectedAt` fields in their tables,
   despite "every record must trace back to a legitimate, valid source
   URL" applying to all records. Added both to each.
4. News has no schema anywhere in the doc. Designed one mirroring Job's
   shape.

None of these are necessarily "wrong" in the original -- they're the kind
of thing that's genuinely ambiguous until you sit down and try to define a
`CREATE TABLE` for it. Worth deciding these for yourself rather than
inheriting my calls silently.

## Project structure

```
src/
  models/schemas.py       Pydantic models for all 5 record types
  crawler/
    async_fetcher.py      Generic bounded-concurrency fetcher, backoff+jitter
    date_parser.py         Relative/absolute/JSON-LD date normalization + freshness
    github_enricher.py     Live GitHub API enrichment (real, rate-limit-aware)
  llm/
    providers.py           Gemini/Groq/DeepSeek (real) + MockProvider (offline)
    extractor.py            Chunking, backoff retry, fallback chain orchestration
  resolver/entity_resolution.py   Normalize + fuzzy match + mapping log
  storage/persist.py       SQLite + the 6-tab xlsx export
  utils/dedup.py           Canonical URL hashing for cross-worker dedup
demo_run.py                 Runs everything end to end, prints + persists
architecture.md              Draft answers to Phase VI's 4 questions -- rewrite in your own words
output/                      demo.db, demo_submission.xlsx, demo_records.json
```

## Extending this toward the real submission

Roughly the order that adds the least confusion at each step:

1. **Swap Mock for real providers** -- add API keys, watch the fallback
   chain hit real Gemini/Groq/DeepSeek.
2. **Real research-paper scraping** -- point a scraper at arXiv's actual
   listing pages or its official API (`export.arxiv.org/api/query`, an
   Atom feed -- prefer this over scraping HTML, same logic as Phase V's
   "can I use an official API" waterfall) instead of the 5 hardcoded
   papers here, run it through the same `chunk_text` -> `extract_with_fallback`
   -> `ResearchPaperRecord` path unchanged.
3. **Startups + Products verticals** -- same shape as the synthetic
   extraction demo in `demo_run.py`, pointed at real directory pages.
   Scale `Fetcher(concurrency=...)` up as you add real URLs.
4. **News + jobs (Phase II)** -- 5 sources each, `is_fresh()` gates what
   survives. `extract_date_from_html()` already handles the metadata
   waterfall; you'll mostly be writing source-specific HTML selectors.
5. **Push past 1,000 records** -- raise `concurrency`, and if a single
   process becomes the bottleneck, move the URL list into Redis/SQS per
   `architecture.md` Q1. No pipeline logic changes.
6. **Rewrite `architecture.md` in your own words** once the above is real
   -- it's currently a scaffold built around a demo that doesn't have
   Startups/Products/News/Jobs data yet.
