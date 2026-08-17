# Architecture notes -- draft

> Read this first: this is a **thinking scaffold**, not a document to submit
> as-is. Phase VI is scored on *your* engineering judgment. Rewrite each
> section in your own words once you've actually wired up the pieces you
> haven't built yet (Startups/Products scraping, news/jobs, real LLM keys) --
> what you'd genuinely do will diverge from this draft in places, and that's
> the point. Target length for the real submission: 3 pages.

## 1. Scale strategy -- 1,000 -> 500,000 records without code changes

The demo's shape already separates "how much work" from "how the work gets
done," which is what makes scaling an infra question instead of a rewrite:

- **Discovery and fetching are decoupled.** `Fetcher` (`async_fetcher.py`)
  takes a `concurrency` parameter and a list of URLs -- it doesn't know or
  care if that list has 5 items or 5 million. Going from the demo's
  `concurrency=5` to `concurrency=200` is a config change.
- **At real scale**, replace the in-memory URL list with a persistent queue
  (Redis / SQS / RabbitMQ). A discovery process enqueues URLs; a pool of
  stateless worker processes pull from the queue, fetch, extract, and
  acknowledge. Adding capacity means adding worker processes/containers
  (Kubernetes HPA on queue depth is the standard pattern) -- again, no code
  change, just replica count.
- **The LLM extraction stage scales independently of the fetch stage** --
  they're separate queues/worker pools, so a slow LLM provider doesn't
  block crawling, and a blocked site doesn't idle your LLM throughput.
- **Idempotency is what makes horizontal scaling safe.** Every record's
  identity is `hash(canonical_url)` (`dedup.py`), computed the same way by
  every worker with no coordination needed -- see Q3.

```
   URL queue (Redis/SQS)          Extraction queue
        |                                |
   N fetch workers  ---records-->   M LLM workers  --> Entity resolution --> DB
   (scale via replica count)        (scale independently)
```

## 2. Handling 413s and 429s across thousands of concurrent extractions

Implemented in `llm/extractor.py`, demoed live in `demo_run.py`:

- **413 (payload too large):** `chunk_text()` estimates tokens (~4
  chars/token) and splits on paragraph boundaries rather than a blind
  `text[:N]` slice, so a chunk boundary never lands mid-sentence or drops
  the one paragraph with the fact you needed. At real scale, swap the
  heuristic for the provider's actual tokenizer and add a relevance ranking
  pass (embed each chunk, keep the top-K by similarity to an extraction
  prompt) instead of "first N chunks" -- cheap enough to run per-document
  and meaningfully improves what survives truncation.
- **429 (rate limited):** `with_backoff_retry()` retries a single provider
  with exponential backoff *and jitter*. Jitter matters at concurrency:
  without it, every worker that got 429'd at once retries at the same
  instant and re-triggers the limit as a synchronized wave. With it,
  retries spread out over the backoff window instead of re-colliding.
- **Fallback, not just retry:** `extract_with_fallback()` gives each
  provider its own bounded retry budget, then moves to the next
  (Gemini -> Groq -> DeepSeek) rather than let one flaky provider stall the
  whole pipeline. The live demo run hit this same pattern unscripted: the
  GitHub star-count fetch got rate limited (403, GitHub's flavor of 429) on
  4 of 5 repos mid-build -- see `github_enricher.py` for the real handling
  and README > "What actually ran live" for what happened.
- **At thousands-of-workers scale**, add a global token-bucket rate limiter
  per provider (e.g. Redis `INCR` + TTL) so the fleet self-limits to just
  under the provider's actual quota, rather than discovering the limit via
  429s from every worker independently.

## 3. Freshness tracking -- never process the same article/job twice

Two separate problems that need two separate mechanisms:

- **Exact duplicates across distributed nodes:** `dedup.py` canonicalizes a
  URL (strips `www.`, trailing slashes, tracking params like `utm_*`) and
  hashes it. Every worker computes the identical hash for the identical
  page with zero coordination, and a `UNIQUE` constraint on that hash
  column (see `persist.py`'s schema) makes a duplicate insert a no-op
  instead of a second row. This is why hashing beats a "have I seen this
  URL" cache: caches need coordination (a shared Redis set works, but the
  DB constraint is the actual source of truth and needs to exist either
  way).
- **"Is this new" when there's no exact prior record:** `date_parser.py`'s
  waterfall (JSON-LD -> meta tags -> `<time>` -> relative-text parsing) plus
  `is_fresh()`'s 24h cutoff. When a source has no extractable date at all,
  the doc's suggested heuristic is "new since last crawl" -- concretely,
  track `last_seen_at` per source domain and treat anything returned by a
  crawl of that source since then as new, accepting the small risk of a
  false positive on a site that occasionally re-serves old content without
  a timestamp.
- **At real scale**, the per-source "last crawl" watermark also needs to be
  a shared, atomically-updated value (not a local variable in one worker's
  memory), since multiple workers may crawl the same source's paginated
  listing concurrently.

## 4. Storage strategy

| Store | Holds | Why this one |
|---|---|---|
| **PostgreSQL** (SQLite in the demo) | Structured Startup/Product/Paper/Job/News records | Relational integrity for the 1:N shapes here (startup -> many products, paper -> one repo), mature tooling, easy `UNIQUE(url_hash)` dedup constraint. Nothing about this workload needs NoSQL's flexibility -- the schema is fixed and known upfront. |
| **Object storage** (S3/GCS; not built in the demo) | Raw HTML/text pre-extraction | Keeping the raw page means a bad LLM extraction is *re-run*, not *re-scraped* -- scraping is the expensive, rate-limited, anti-bot-fighting step; re-running extraction against cached raw text is cheap. |
| **Redis** (not built in the demo) | Queues, per-source rate-limit counters, "last crawl" watermarks | Sub-millisecond ops for exactly the coordination points above; nothing here needs durability beyond a queue's normal guarantees. |
| **Vector DB** (not built in the demo) | Paper/product embeddings | "Find papers similar to X" or "find competitors of this startup" is a similarity query, which relational `WHERE` clauses can't express -- needs pgvector (simplest: same Postgres instance) or a dedicated store (Qdrant/Pinecone) once volume/query-latency needs outgrow pgvector. |
| **Graph DB** (not built in the demo) | Entity relationships (startup -> product, author -> paper, org -> repo) | The doc's own example -- OpenAI -develops-> ChatGPT -employs-> researcher -- is a multi-hop traversal query ("find all papers connected to this startup within 2 hops"). That's natural in Neo4j/Neptune and painful as recursive SQL joins. Given the added operational cost of a fifth datastore, I'd only stand this up once a concrete multi-hop query actually needs it -- Postgres foreign keys cover the 1-hop relationships the demo's schemas already express. |

Justifying "why not just one database": each store above is answering a
structurally different question (exact-match lookup, blob retrieval,
sub-ms counters, similarity search, graph traversal), and forcing all five
into one engine means picking the one that's *worst* at four of the five.
