"""
arXiv Literature Retrieval Script

Usage:
    python arxiv_query.py
    python arxiv_query.py --until 2026-11-30 --out arxiv_results.xlsx

Dependencies:
    pip install requests feedparser pandas openpyxl
"""

from __future__ import annotations

import argparse
import re
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import feedparser
import pandas as pd
import requests

ARXIV_API_URL = "https://export.arxiv.org/api/query"
USER_AGENT = "GeoAgenticRAG-SystematicReview/1.0 (academic literature retrieval)"
ILLEGAL_EXCEL_RE = re.compile(r"[\x00-\x08\x0b-\x0c\x0e-\x1f]")

AGENTIC_REGEX = re.compile(
    r"\b(?:"
    r"agentic\s+ai"
    r"|ai\s+agent\w*"
    r"|autonomous\s+agent\w*"
    r"|llm\s+agent\w*"
    r"|multi[\s\-]?agent\w*"
    r"|langgraph"
    r"|tool[\s\-]?use"
    r"|copilot"
    r")\b",
    re.IGNORECASE,
)

RAG_EXPLICIT_REGEX = re.compile(
    r"\bretrieval[\s\-]+augment\w*\s+generation\b",
    re.IGNORECASE,
)
RAG_ACRONYM_REGEX = re.compile(r"\bRAG\b")  # Case-sensitive to avoid English word "rag"
RAG_COMPANION_REGEX = re.compile(
    r"\b(?:llm|language\s+model\w*|retrieval)\b",
    re.IGNORECASE,
)

GEO_REGEX = re.compile(
    r"\b(?:"
    r"geospatial"
    r"|gis"
    r"|geographic\s+information\s+system\w*"
    r"|spatial\s+data"
    r"|geoinformation"
    r"|geo-information"
    r"|geospatial\s+knowledge\s+graph\w*"
    r"|spatial\s+knowledge\s+graph\w*"
    r"|remote\s+sensing"
    r"|earth\s+observation"
    r"|satellite\s+imag\w*"
    r"|aerial\s+imag\w*"
    r"|lidar"
    r"|drone\s+imag\w*"
    r")\b",
    re.IGNORECASE,
)


def matches_section2_query(title: str, abstract: str) -> tuple[bool, bool, bool]:
    """Check whether title + abstract satisfies Section 2's unified query.

    Returns (matches_all, has_agentic, has_rag).
    """
    text = f"{title or ''} {abstract or ''}"
    has_geo = bool(GEO_REGEX.search(text))
    if not has_geo:
        return False, False, False

    has_agentic = bool(AGENTIC_REGEX.search(text))
    has_rag = bool(RAG_EXPLICIT_REGEX.search(text)) or (
        bool(RAG_ACRONYM_REGEX.search(text)) and bool(RAG_COMPANION_REGEX.search(text))
    )
    return (has_agentic or has_rag), has_agentic, has_rag


def build_field_or(terms: list[str]) -> str:
    """Build an arXiv ti: OR abs: clause for a list of terms/phrases."""
    clauses = []
    for t in terms:
        if " " in t or "-" in t:
            clauses.append(f'ti:"{t}" OR abs:"{t}"')
        else:
            clauses.append(f"ti:{t} OR abs:{t}")
    return "(" + " OR ".join(clauses) + ")"


def build_arxiv_subqueries() -> list[tuple[str, str]]:
    """Split the unified query into compact arXiv API sub-queries to avoid URL limits."""
    geo_part_1 = build_field_or(
        [
            "geospatial",
            "GIS",
            "geographic information system",
            "geographic information systems",
            "spatial data",
            "geoinformation",
            "geo-information",
            "geospatial knowledge graph",
            "spatial knowledge graph",
        ]
    )
    geo_part_2 = build_field_or(
        [
            "remote sensing",
            "earth observation",
            "satellite image",
            "satellite imagery",
            "satellite images",
            "aerial image",
            "aerial imagery",
            "aerial images",
            "LiDAR",
            "drone image",
            "drone imagery",
            "drone images",
        ]
    )

    agentic_clause = build_field_or(
        [
            "agentic AI",
            "AI agent",
            "AI agents",
            "autonomous agent",
            "autonomous agents",
            "LLM agent",
            "LLM agents",
            "multi-agent",
            "multi agent",
            "multiagent",
            "LangGraph",
            "tool-use",
            "tool use",
            "copilot",
        ]
    )

    rag_clause = build_field_or(
        [
            "retrieval-augmented generation",
            "retrieval augmented generation",
            "RAG",
        ]
    )

    return [
        ("Agentic x Geo (GIS/Spatial)", f"({agentic_clause}) AND ({geo_part_1})"),
        ("Agentic x Geo (RS/EO/LiDAR)", f"({agentic_clause}) AND ({geo_part_2})"),
        ("RAG x Geo (GIS/Spatial)", f"({rag_clause}) AND ({geo_part_1})"),
        ("RAG x Geo (RS/EO/LiDAR)", f"({rag_clause}) AND ({geo_part_2})"),
    ]


def canonical_arxiv_id(raw_id: str) -> tuple[str, str]:
    """Return (full_id_with_version, base_id_without_version)."""
    slug = (raw_id or "").rstrip("/").split("/abs/")[-1].strip()
    base = re.sub(r"v\d+$", "", slug)
    return slug, base


def clean_excel_value(val: Any) -> Any:
    if isinstance(val, str):
        return ILLEGAL_EXCEL_RE.sub("", val)
    return val


def fetch_subquery(
    label: str,
    search_query: str,
    start_date: datetime,
    end_date: datetime | None,
    page_size: int = 200,
    delay: float = 3.1,
    max_records_per_subquery: int = 5000,
) -> list[dict[str, Any]]:
    """Paginate through all results of one arXiv sub-query sorted newest-first."""
    headers = {"User-Agent": USER_AGENT}
    collected: list[dict[str, Any]] = []
    start = 0

    print(f"\n[arXiv] Running sub-query: {label}")
    while start < max_records_per_subquery:
        params = {
            "search_query": search_query,
            "start": start,
            "max_results": page_size,
            "sortBy": "submittedDate",
            "sortOrder": "descending",
        }
        for attempt in range(4):
            resp = requests.get(ARXIV_API_URL, params=params, headers=headers, timeout=45)
            if resp.status_code in (429, 500, 502, 503):
                wait = delay * (attempt + 2)
                print(f"  [WARN] HTTP {resp.status_code}; retrying in {wait:.1f}s...")
                time.sleep(wait)
                continue
            resp.raise_for_status()
            break

        feed = feedparser.parse(resp.text)
        total_reported = int(feed.feed.get("opensearch_totalresults", 0) or 0)
        entries = feed.entries or []
        if start == 0:
            print(f"  API reported total hits: {total_reported}")
        if not entries:
            break

        stop_due_to_date = False
        for e in entries:
            pub_dt = datetime.strptime(e.published, "%Y-%m-%dT%H:%M:%SZ")
            if pub_dt < start_date:
                # Because results are sorted descending by submittedDate, we can stop here.
                stop_due_to_date = True
                break
            if end_date and pub_dt > end_date:
                continue

            full_id, base_id = canonical_arxiv_id(e.get("id", ""))
            title = re.sub(r"\s+", " ", (e.get("title") or "")).strip()
            summary = re.sub(r"\s+", " ", (e.get("summary") or "")).strip()
            authors = "; ".join(a.name for a in (e.get("authors") or []) if getattr(a, "name", None))
            categories = "; ".join(t.term for t in (e.get("tags") or []) if getattr(t, "term", None))
            primary_cat = ""
            if isinstance(e.get("arxiv_primary_category"), dict):
                primary_cat = e["arxiv_primary_category"].get("term", "")

            pdf_link = ""
            for lnk in e.get("links") or []:
                if lnk.get("title") == "pdf" or lnk.get("type") == "application/pdf":
                    pdf_link = lnk.get("href", "")
                    break

            collected.append(
                {
                    "source_db": "arXiv",
                    "arxiv_id": full_id,
                    "arxiv_id_base": base_id,
                    "doi": e.get("arxiv_doi") or f"10.48550/arXiv.{base_id}",
                    "title": title,
                    "authors": authors,
                    "year": pub_dt.year,
                    "published_date": pub_dt.strftime("%Y-%m-%d"),
                    "updated_date": (e.get("updated") or "")[:10],
                    "primary_category": primary_cat,
                    "categories": categories,
                    "venue": e.get("arxiv_journal_ref") or "arXiv",
                    "comment": re.sub(r"\s+", " ", (e.get("arxiv_comment") or "")).strip(),
                    "abstract": summary,
                    "url": e.get("link") or f"https://arxiv.org/abs/{base_id}",
                    "pdf_link": pdf_link,
                }
            )

        print(f"  Batch start={start}: fetched {len(entries)} entries (kept {len(collected)} in date range)")
        if stop_due_to_date or len(entries) < page_size or (start + page_size) >= total_reported:
            break
        start += page_size
        time.sleep(delay)

    return collected


def save_excel_and_csv(df: pd.DataFrame, out_xlsx: Path) -> None:
    """Save DataFrame to styled Excel (.xlsx) and companion CSV."""
    clean_df = df.copy()
    for col in clean_df.columns:
        clean_df[col] = clean_df[col].map(clean_excel_value)

    out_xlsx.parent.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(out_xlsx, engine="openpyxl") as writer:
        clean_df.to_excel(writer, sheet_name="arXiv_Results", index=False)
        ws = writer.sheets["arXiv_Results"]
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions
        for idx, col in enumerate(clean_df.columns, start=1):
            max_len = max(
                len(str(col)),
                int(clean_df[col].astype(str).str.len().quantile(0.9)) if len(clean_df) else 10,
            )
            ws.column_dimensions[ws.cell(1, idx).column_letter].width = min(max(max_len + 2, 12), 55)

    out_csv = out_xlsx.with_suffix(".csv")
    clean_df.to_csv(out_csv, index=False, encoding="utf-8-sig")
    print(f"Saved Excel: {out_xlsx} ({len(clean_df)} rows)")
    print(f"Saved CSV:   {out_csv}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Retrieve arXiv records for the systematic review.")
    parser.add_argument("--since", default="2022-01-01", help="Start date inclusive (YYYY-MM-DD).")
    parser.add_argument(
        "--until",
        default=None,
        help="Optional end date inclusive (YYYY-MM-DD) for snapshot reproducibility.",
    )
    parser.add_argument("--delay", type=float, default=3.1, help="Seconds between API requests (>=3s recommended).")
    parser.add_argument("--out", default="arxiv_results.xlsx")
    args = parser.parse_args()

    start_date = datetime.strptime(args.since, "%Y-%m-%d")
    end_date = datetime.strptime(args.until, "%Y-%m-%d").replace(hour=23, minute=59, second=59) if args.until else None

    all_candidates: dict[str, dict[str, Any]] = {}
    for label, subq in build_arxiv_subqueries():
        rows = fetch_subquery(
            label=label,
            search_query=subq,
            start_date=start_date,
            end_date=end_date,
            delay=args.delay,
        )
        for row in rows:
            all_candidates[row["arxiv_id_base"]] = row
        time.sleep(args.delay)

    print(f"\nTotal unique arXiv candidates before exact Section 2 regex verification: {len(all_candidates)}")

    verified: list[dict[str, Any]] = []
    for row in all_candidates.values():
        ok, has_agentic, has_rag = matches_section2_query(row["title"], row["abstract"])
        if ok:
            row["matched_agentic_term"] = has_agentic
            row["matched_rag_term"] = has_rag
            verified.append(row)

    df = pd.DataFrame(verified)
    if not df.empty:
        df = df.sort_values(by=["published_date", "arxiv_id_base"], ascending=[False, True]).reset_index(drop=True)
        print(f"Total verified arXiv records matching Section 2 query: {len(df)}")
        print("\nSummary by year:")
        print(df["year"].value_counts(dropna=False).sort_index().to_string())
    else:
        print("Total verified arXiv records matching Section 2 query: 0")

    save_excel_and_csv(df, Path(args.out))


if __name__ == "__main__":
    main()
