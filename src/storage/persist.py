
import json
import sqlite3
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Font

_SCHEMA = """
CREATE TABLE IF NOT EXISTS research_papers (
    url_hash TEXT PRIMARY KEY,
    title TEXT, authors TEXT, paper_url TEXT, github_url TEXT,
    github_stars INTEGER, published_date TEXT, collected_at TEXT
);
CREATE TABLE IF NOT EXISTS startups (
    url_hash TEXT PRIMARY KEY,
    entity_name TEXT, employee_count INTEGER,
    source_name TEXT, source_url TEXT, collected_at TEXT
);
CREATE TABLE IF NOT EXISTS entity_mapping_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    raw_name TEXT, canonical_name TEXT, confidence REAL
);
"""


def init_db(db_path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.executescript(_SCHEMA)
    return conn


def persist_papers(conn: sqlite3.Connection, papers: list[dict]) -> None:
    for p in papers:
        conn.execute(
            "INSERT OR REPLACE INTO research_papers VALUES (?,?,?,?,?,?,?,?)",
            (p["url_hash"], p["title"], json.dumps(p["authors"]), p["paper_url"],
             p.get("github_url"), p.get("github_stars"), p["published_date"], p["collected_at"]),
        )
    conn.commit()


def persist_mapping_log(conn: sqlite3.Connection, entries: list) -> None:
    conn.executemany(
        "INSERT INTO entity_mapping_log (raw_name, canonical_name, confidence) VALUES (?,?,?)",
        [(e.raw_name, e.canonical_name, e.confidence) for e in entries],
    )
    conn.commit()


_HEADER_FONT = Font(name="Arial", bold=True)
_BODY_FONT = Font(name="Arial")
_NOTE_FONT = Font(name="Arial", italic=True, color="808080")


def _write_sheet(wb: Workbook, title: str, headers: list[str], rows: list[list]):
    ws = wb.create_sheet(title)
    ws.append(headers)
    for cell in ws[1]:
        cell.font = _HEADER_FONT
    for row in rows:
        ws.append(row)
        for cell in ws[ws.max_row]:
            cell.font = _BODY_FONT
    ws.freeze_panes = "A2"
    for col in ws.columns:
        width = max((len(str(c.value)) for c in col if c.value is not None), default=10)
        ws.column_dimensions[col[0].column_letter].width = min(max(width + 2, 12), 60)
    return ws


def export_xlsx(
    output_path: str,
    research_papers: list[dict],
    mapping_log: list,
    sample_startup: dict,
    sample_product: dict,
) -> str:
    """Builds the 6-tab workbook the deliverable spec asks for. Startups/
    Products/Jobs/News carry one clearly-marked SAMPLE row each (per the
    xlsx skill's rule for a workbook someone else will fill in) instead of
    fabricated bulk data -- there is no legitimate source for 1,000 rows of
    real ones from inside this sandbox. Research Papers and the Entity
    Mapping Log carry real, live data (GitHub API + the resolver demo)."""
    wb = Workbook()
    wb.remove(wb.active)

    _write_sheet(
        wb, "Startups",
        ["schemaVersion", "recordType", "source.name", "source.url",
         "content.entityName", "content.data.employeeCount", "collectedAt", "note"],
        [[sample_startup["schemaVersion"], sample_startup["recordType"],
          sample_startup["source"]["name"], sample_startup["source"]["url"],
          sample_startup["content"]["entityName"],
          sample_startup["content"]["data"]["employeeCount"],
          sample_startup["collectedAt"],
          "SAMPLE ROW from a synthetic fixture -- not scraped. Replace via your scraper."]],
    )

    _write_sheet(
        wb, "Products",
        ["schemaVersion", "recordType", "source.name", "source.url",
         "content.productName", "content.startupName", "content.pricingModel",
         "collectedAt", "note"],
        [[sample_product["schemaVersion"], sample_product["recordType"],
          sample_product["source"]["name"], sample_product["source"]["url"],
          sample_product["content"]["productName"], sample_product["content"]["startupName"],
          sample_product["content"]["pricingModel"], sample_product["collectedAt"],
          "SAMPLE ROW -- not scraped. Replace via your scraper."]],
    )

    _write_sheet(
        wb, "Research Papers",
        ["schemaVersion", "recordType", "content.title", "content.authors",
         "content.paper_url", "content.github_url", "content.github_stars",
         "content.published_date", "collectedAt"],
        [[p["schemaVersion"], p["recordType"], p["title"], "; ".join(p["authors"]),
          p["paper_url"], p.get("github_url"), p.get("github_stars"),
          p["published_date"], p["collected_at"]] for p in research_papers],
    )

    _write_sheet(
        wb, "Jobs",
        ["schemaVersion", "recordType", "source.name", "source.url",
         "content.company", "content.date", "content.is_remote",
         "content.role_family", "collectedAt", "note"],
        [["1.0", "JOB", "", "", "", "", "", "",
          "", "EMPTY -- wire up Phase II (5 job boards, 24h freshness filter) to populate this tab."]],
    )

    _write_sheet(
        wb, "News",
        ["schemaVersion", "recordType", "source.name", "source.url",
         "content.title", "content.summary", "content.published_date", "collectedAt", "note"],
        [["1.0", "NEWS", "", "", "", "", "", "",
          "EMPTY -- wire up Phase II (5 news sources, 24h freshness filter) to populate this tab."]],
    )

    _write_sheet(
        wb, "Entity Mapping Log",
        ["raw_name", "canonical_name", "confidence"],
        [[e.raw_name, e.canonical_name, e.confidence] for e in mapping_log],
    )

    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    wb.save(output_path)
    return output_path
