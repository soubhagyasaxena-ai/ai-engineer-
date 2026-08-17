
import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path

from src.crawler.date_parser import extract_date_from_html, is_fresh, normalize_date
from src.crawler.github_enricher import enrich_all
from src.llm.extractor import chunk_text, extract_with_fallback
from src.llm.providers import MockProvider
from src.models.schemas import ProductRecord, ResearchPaperRecord, StartupRecord
from src.resolver.entity_resolution import EntityResolver
from src.storage.persist import export_xlsx, init_db, persist_mapping_log, persist_papers
from src.utils.dedup import url_hash

OUTPUT_DIR = Path(__file__).parent / "output"


def banner(title: str) -> None:
    print(f"\n{'=' * 78}\n{title}\n{'=' * 78}")


# ---------------------------------------------------------------- Phase IV --
def run_entity_resolution_demo() -> EntityResolver:
    banner("PHASE IV -- Entity resolution (real, deterministic)")
    seed = [
        "OpenAI", "Anthropic", "Google DeepMind", "Meta AI", "NVIDIA",
        "Hugging Face", "Mistral AI", "Cohere", "Stability AI", "xAI",
        "Perplexity AI", "Scale AI", "Databricks", "Together AI", "Microsoft AI",
    ]
    raw_names = [
        "Open AI", "OpenAI Inc.", "OpenAI, Inc.", "Anthropic, PBC", "anthropic",
        "Meta AI Inc", "Meta Platforms AI", "Googl DeepMind", "Hugging Face, Inc.",
        "HuggingFace", "Mistral AI SAS", "NVIDIA Corporation", "Nvidia Corp.",
        "A Totally Unrelated Startup Co",
    ]
    resolver = EntityResolver(canonical_names=seed)
    for raw in raw_names:
        e = resolver.resolve(raw)
        print(f"  {e.raw_name:32s} -> {e.canonical_name:20s} (confidence {e.confidence})")
    return resolver


# ----------------------------------------------------------------- Phase II --
def run_date_parser_demo() -> None:
    banner("PHASE II -- Date normalization + 24h freshness filter (real)")
    now = datetime.now(timezone.utc)
    samples = [
        "2 hours ago", "45 minutes ago", "3 days ago", "1 week ago",
        now.strftime("%Y-%m-%dT%H:%M:%SZ"), "August 16, 2026", "16 Aug 2026",
    ]
    for raw in samples:
        dt = normalize_date(raw, now=now)
        fresh = is_fresh(dt, now=now) if dt else False
        print(f"  {raw:28s} -> {str(dt):32s} fresh(<=24h): {fresh}")

    print("\n  HTML metadata waterfall (meta tag -> JSON-LD -> <time> -> none):")
    for html in [
        '<meta property="article:published_time" content="2026-08-16T09:30:00Z">',
        '<script type="application/ld+json">{"datePublished": "2026-08-15T22:00:00Z"}</script>',
        '<time datetime="2026-08-14T08:00:00Z">Aug 14</time>',
        "<div>no date anywhere in this page</div>",
    ]:
        print(f"    extracted: {extract_date_from_html(html)!r}")


# ---------------------------------------------------------------- Phase III --
def run_chunking_demo() -> None:
    banner("PHASE III -- Chunking, the 413 defense (real)")
    long_text = "\n\n".join(
        f"Paragraph {i}: " + ("This section discusses the company's product roadmap. " * 15)
        for i in range(40)
    )
    print(f"  Input: {len(long_text):,} chars (~{len(long_text) // 4:,} estimated tokens)")
    chunks = chunk_text(long_text, max_tokens=3000)
    print(f"  Split into {len(chunks)} chunk(s), each under the 3,000 token budget:")
    for i, c in enumerate(chunks):
        print(f"    chunk {i}: {len(c):,} chars (~{len(c) // 4:,} tokens)")


async def run_llm_fallback_demo() -> None:
    banner("PHASE III -- LLM fallback chain + exponential backoff w/ jitter (simulated providers)")
    print("  Scripted scenario, matching the assignment's own example:")
    print("  Gemini 429s until its retry budget is exhausted -> Groq 429s once, then succeeds.\n")
    providers = [
        MockProvider("gemini-flash", fail_times=99, fail_code=429),  # always 429s
        MockProvider("groq-llama3", fail_times=1, fail_code=429),    # 429s once, then OK
        MockProvider("deepseek", fail_times=0),
    ]
    result = await extract_with_fallback(providers, prompt="extract startup info", max_retries_per_provider=2)
    print(f"\n  Pipeline continued -- provider_used={result['provider_used']!r}")


SAMPLE_STARTUP_HTML = """
<div>
  <h1>Nimbus AI launches enterprise agent platform</h1>
  <p>Nimbus AI [SYNTHETIC TEST FIXTURE -- not a real company] is a startup
  building AI agents for enterprise automation.</p>
  <p>The company currently has 120 employees and is headquartered in a
  fictional test city used only to exercise the extraction pipeline.</p>
</div>
"""


async def run_extraction_demo() -> StartupRecord:
    banner("PHASE III -- Raw HTML -> LLM -> schema-validated JSON")
    print("  Fixture: a SYNTHETIC startup page (not real -- see SAMPLE_STARTUP_HTML above).")
    print("  Proves the extraction path end-to-end; swap in a real scraped page + a real")
    print("  provider and nothing else in this function changes.\n")

    chunks = chunk_text(SAMPLE_STARTUP_HTML, max_tokens=500)
    providers = [MockProvider(
        "groq-llama3", fail_times=0,
        canned_response=json.dumps({"entityName": "Nimbus AI", "employeeCount": 120}),
    )]
    result = await extract_with_fallback(providers, prompt=chunks[0])
    extracted = json.loads(result["raw_text"])
    print(f"  Extracted via {result['provider_used']}: {extracted}")

    record = StartupRecord(
        source={"name": "Synthetic fixture", "url": "https://example.com/synthetic-fixture-not-real"},
        content={"entityName": extracted["entityName"], "data": {"employeeCount": extracted["employeeCount"]}},
    )
    print(f"  Schema-validated OK (recordType={record.recordType})")
    return record


# ------------------------------------------------------------ Phase I (REAL) --
PAPER_REPOS = [
    {
        "title": "Attention Is All You Need",
        "authors": ["Ashish Vaswani", "Noam Shazeer", "Niki Parmar", "Jakob Uszkoreit",
                    "Llion Jones", "Aidan N. Gomez", "Lukasz Kaiser", "Illia Polosukhin"],
        "paper_url": "https://arxiv.org/abs/1706.03762",
        "published_date": "2017-06-12T00:00:00Z",
        "owner_repo": "tensorflow/tensor2tensor",
    },
    {
        "title": "BERT: Pre-training of Deep Bidirectional Transformers for Language Understanding",
        "authors": ["Jacob Devlin", "Ming-Wei Chang", "Kenton Lee", "Kristina Toutanova"],
        "paper_url": "https://arxiv.org/abs/1810.04805",
        "published_date": "2018-10-11T00:00:00Z",
        "owner_repo": "google-research/bert",
    },
    {
        "title": "Deep Residual Learning for Image Recognition",
        "authors": ["Kaiming He", "Xiangyu Zhang", "Shaoqing Ren", "Jian Sun"],
        "paper_url": "https://arxiv.org/abs/1512.03385",
        "published_date": "2015-12-10T00:00:00Z",
        "owner_repo": "KaimingHe/deep-residual-networks",
    },
    {
        "title": "Robust Speech Recognition via Large-Scale Weak Supervision",
        "authors": ["Alec Radford", "Jong Wook Kim", "Tao Xu", "Greg Brockman",
                    "Christine McLeavey", "Ilya Sutskever"],
        "paper_url": "https://arxiv.org/abs/2212.04356",
        "published_date": "2022-12-06T00:00:00Z",
        "owner_repo": "openai/whisper",
    },
    {
        "title": "Segment Anything",
        "authors": ["Alexander Kirillov", "Eric Mintun", "Nikhila Ravi", "Hanzi Mao",
                    "Chloe Rolland", "Laura Gustafson", "Tete Xiao", "Spencer Whitehead",
                    "Alexander C. Berg", "Wan-Yen Lo", "Piotr Dollar", "Ross Girshick"],
        "paper_url": "https://arxiv.org/abs/2304.02643",
        "published_date": "2023-04-05T00:00:00Z",
        "owner_repo": "facebookresearch/segment-anything",
    },
]


async def run_github_enrichment_demo() -> list[dict]:
    banner("PHASE I -- Research papers vertical (LIVE data from api.github.com)")
    print(f"  Fetching current star counts for {len(PAPER_REPOS)} repos concurrently...\n")
    stars = await enrich_all([p["owner_repo"] for p in PAPER_REPOS], concurrency=5)
    by_repo = {s["owner_repo"]: s for s in stars}

    records = []
    now_iso = datetime.now(timezone.utc).isoformat()
    for paper in PAPER_REPOS:
        gh = by_repo[paper["owner_repo"]]
        stars_display = gh.get("stars") if gh.get("stars") is not None else "ERR"
        record = ResearchPaperRecord(content={
            "title": paper["title"],
            "authors": paper["authors"],
            "paper_url": paper["paper_url"],
            "github_url": gh.get("html_url"),
            "github_stars": gh.get("stars"),
            "published_date": paper["published_date"],
        })
        print(f"  {paper['title'][:45]:45s} | {paper['owner_repo']:32s} | {str(stars_display):>7} stars")
        records.append({
            "url_hash": url_hash(paper["paper_url"]),
            "schemaVersion": record.schemaVersion,
            "recordType": record.recordType,
            "title": record.content.title,
            "authors": record.content.authors,
            "paper_url": record.content.paper_url,
            "github_url": record.content.github_url,
            "github_stars": record.content.github_stars,
            "published_date": paper["published_date"],
            "collected_at": now_iso,
        })
    return records


def run_dedup_demo() -> None:
    banner("PHASE VI Q3 -- Distributed dedup via canonical URL hash (real)")
    a = "https://example.com/company/acme-ai/"
    b = "https://www.example.com/company/acme-ai?utm_source=twitter"
    print(f"  Worker 1 finds: {a}")
    print(f"  Worker 2 finds: {b}")
    print(f"  hash(A) == hash(B): {url_hash(a) == url_hash(b)}  -> {url_hash(a)[:16]}...  (second insert = SKIP)")


async def main() -> None:
    resolver = run_entity_resolution_demo()
    run_date_parser_demo()
    run_chunking_demo()
    await run_llm_fallback_demo()
    startup_record = await run_extraction_demo()
    papers = await run_github_enrichment_demo()
    run_dedup_demo()

    banner("PERSISTING")
    OUTPUT_DIR.mkdir(exist_ok=True)
    conn = init_db(str(OUTPUT_DIR / "demo.db"))
    persist_papers(conn, papers)
    persist_mapping_log(conn, resolver.mapping_log)
    print(f"  SQLite -> {OUTPUT_DIR / 'demo.db'}")

    sample_product = ProductRecord(
        source={"name": "Synthetic fixture", "url": "https://example.com/synthetic-fixture-not-real"},
        content={"productName": "Nimbus Agent Studio", "startupName": "Nimbus AI", "pricingModel": "FREEMIUM"},
    )
    xlsx_path = export_xlsx(
        str(OUTPUT_DIR / "demo_submission.xlsx"),
        research_papers=papers,
        mapping_log=resolver.mapping_log,
        sample_startup=json.loads(startup_record.model_dump_json()),
        sample_product=json.loads(sample_product.model_dump_json()),
    )
    print(f"  XLSX   -> {xlsx_path}")

    json_path = OUTPUT_DIR / "demo_records.json"
    with open(json_path, "w") as f:
        json.dump({
            "research_papers": papers,
            "entity_mapping_log": [e.__dict__ for e in resolver.mapping_log],
        }, f, indent=2, default=str)
    print(f"  JSON   -> {json_path}")

    banner("DONE")


if __name__ == "__main__":
    asyncio.run(main())
