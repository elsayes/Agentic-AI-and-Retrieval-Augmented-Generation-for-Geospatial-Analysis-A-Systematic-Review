"""
Web of Science (WoS Starter API v1) Literature Retrieval Script

Usage:
    python query_wos.py
    python query_wos.py --until 2026-11-30 --out wos_results.xlsx

Dependencies:
    pip install requests pandas openpyxl
"""

from __future__ import annotations

import argparse
import os
import re
import time
from pathlib import Path
from typing import Any

import pandas as pd
import requests

# ADD YOUR API KEY HERE
DEFAULT_API_KEY = ""
WOS_STARTER_URL = "https://api.clarivate.com/apis/wos-starter/v1/documents"

ILLEGAL_EXCEL_RE = re.compile(r"[\x00-\x08\x0b-\x0c\x0e-\x1f]")


def sanitize_query(q: str) -> str:
    return re.sub(r"\s+", " ", (q or "").strip())


def build_wos_query(
    start_year: int = 2022,
    end_year: int = 2027,
    expand_same: bool = False,
) -> str:
    """Build the Web of Science Topic (TS) query matching Section 2 of the manuscript.

    Notes:
    - TS searches Title, Abstract, Author Keywords, and Keywords Plus in WoS Starter API.
    - No document type (DT) restriction is applied (per Section 2).
    - Uses exact Agentic_Terms, RAG_Terms (including SAME), and Geo_Terms from Section 2.
    """
    agentic_terms = (
        '"agentic AI" OR "AI agent*" OR "autonomous agent*" OR "LLM agent*" '
        'OR "multi?agent*" OR "LangGraph" OR "tool?use" OR "copilot"'
    )

    if expand_same:
        rag_same = (
            '("RAG" SAME "LLM") OR ("RAG" SAME "language model*") OR ("RAG" SAME "retrieval")'
        )
    else:
        rag_same = '"RAG" SAME ("LLM" OR "language model*" OR "retrieval")'

    rag_terms = (
        '"retrieval-augmented generation" OR "retrieval augmented generation" '
        'OR "retrieval-augment* generation" OR "retrieval augment* generation" '
        f"OR ({rag_same})"
    )

    geo_terms = (
        '"geospatial" OR "GIS" OR "geographic information system*" '
        'OR "spatial data" OR "geoinformation" OR "geo-information" '
        'OR "geospatial knowledge graph*" OR "spatial knowledge graph*" '
        'OR "remote sensing" OR "earth observation" OR "satellite imag*" '
        'OR "aerial imag*" OR "LiDAR" OR "drone imag*"'
    )

    ts_clause = f"TS=((({agentic_terms}) OR ({rag_terms})) AND ({geo_terms}))"
    py_clause = f"PY=({start_year}-{end_year})"
    return sanitize_query(f"({ts_clause}) AND ({py_clause})")


def clean_excel_value(val: Any) -> Any:
    if isinstance(val, str):
        return ILLEGAL_EXCEL_RE.sub("", val)
    return val


def parse_wos_hit(hit: dict[str, Any]) -> dict[str, Any]:
    """Normalize a WoS Starter API v1 hit into a flat record."""
    source = hit.get("source") or {}
    identifiers = hit.get("identifiers") or {}
    names = hit.get("names") or {}
    keywords = hit.get("keywords") or {}
    links = hit.get("links") or {}

    authors_list = []
    for a in names.get("authors") or []:
        if isinstance(a, dict):
            name = a.get("displayName") or a.get("wosStandard") or ""
            if name:
                authors_list.append(name)

    citations_total = ""
    for c in hit.get("citations") or []:
        if isinstance(c, dict) and c.get("db") == "WOS":
            citations_total = c.get("count", "")
            break
    if citations_total == "" and hit.get("citations"):
        first_c = hit["citations"][0]
        if isinstance(first_c, dict):
            citations_total = first_c.get("count", "")

    pub_year = source.get("publishYear")
    pub_month = source.get("publishMonth") or ""
    pages = source.get("pages") or {}
    page_range = pages.get("range") if isinstance(pages, dict) else str(pages or "")

    types = hit.get("types") or []
    source_types = hit.get("sourceTypes") or []

    return {
        "source_db": "Web of Science",
        "uid": hit.get("uid") or "",
        "doi": identifiers.get("doi") or "",
        "title": hit.get("title") or "",
        "authors": "; ".join(authors_list),
        "year": int(pub_year) if str(pub_year or "").isdigit() else None,
        "publish_month": pub_month,
        "venue": source.get("sourceTitle") or "",
        "source_types": "; ".join(str(x) for x in source_types),
        "doc_types": "; ".join(str(x) for x in types),
        "volume": source.get("volume") or "",
        "issue": source.get("issue") or "",
        "page_range": page_range or "",
        "issn": identifiers.get("issn") or "",
        "eissn": identifiers.get("eissn") or "",
        "isbn": identifiers.get("isbn") or "",
        "cited_by_count": citations_total,
        "keywords": "; ".join(str(k) for k in (keywords.get("authorKeywords") or [])),
        "abstract": "",  # WoS Starter API v1 does not return abstracts
        "url": links.get("record") or "",
    }


def fetch_wos_starter(
    query: str,
    api_key: str,
    db: str = "WOS",
    limit: int = 50,
    delay: float = 0.3,
) -> list[dict[str, Any]]:
    """Fetch all matching records from Clarivate WoS Starter API v1."""
    headers = {
        "X-ApiKey": api_key,
        "Accept": "application/json",
    }

    records: list[dict[str, Any]] = []
    page = 1
    total: int | None = None

    while True:
        params = {
            "db": db,
            "q": query,
            "limit": limit,
            "page": page,
        }
        resp = requests.get(WOS_STARTER_URL, headers=headers, params=params, timeout=45)

        if resp.status_code == 429:
            retry_after = int(resp.headers.get("Retry-After", "5"))
            print(f"[WARN] Rate limited (HTTP 429). Sleeping {retry_after}s...")
            time.sleep(retry_after)
            continue

        if resp.status_code == 400 and page == 1:
            raise ValueError(f"WoS Starter API rejected query syntax (HTTP 400): {resp.text[:500]}")

        if not resp.ok:
            raise RuntimeError(f"WoS Starter API error HTTP {resp.status_code}: {resp.text[:500]}")

        data = resp.json()
        meta = data.get("metadata") or {}
        if total is None:
            total = int(meta.get("total", 0))
            print(f"Web of Science total reported hits: {total}")
            if total == 0:
                break

        hits = data.get("hits") or []
        if not hits:
            break

        for hit in hits:
            records.append(parse_wos_hit(hit))

        print(f"  Fetched page {page}: {len(records)} / {total} records")

        if len(records) >= total or len(hits) < limit:
            break
        page += 1
        time.sleep(delay)

    return records


def save_excel_and_csv(df: pd.DataFrame, out_xlsx: Path) -> None:
    """Save DataFrame to styled Excel (.xlsx) and companion CSV."""
    clean_df = df.copy()
    for col in clean_df.columns:
        clean_df[col] = clean_df[col].map(clean_excel_value)

    out_xlsx.parent.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(out_xlsx, engine="openpyxl") as writer:
        clean_df.to_excel(writer, sheet_name="WoS_Results", index=False)
        ws = writer.sheets["WoS_Results"]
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
    parser = argparse.ArgumentParser(description="Retrieve Web of Science records for the systematic review.")
    parser.add_argument(
        "--api-key",
        default=os.environ.get("STARTER_APIKEY") or os.environ.get("WOS_API_KEY") or DEFAULT_API_KEY,
    )
    parser.add_argument("--db", default="WOS")
    parser.add_argument("--start-year", type=int, default=2022)
    parser.add_argument("--end-year", type=int, default=2027)
    parser.add_argument(
        "--until",
        default=None,
        help="Optional upper cutoff date (YYYY-MM-DD) added as DOP=(2022-01-01/YYYY-MM-DD) when supported.",
    )
    parser.add_argument("--out", default="wos_results.xlsx")
    args = parser.parse_args()

    query = build_wos_query(args.start_year, args.end_year, expand_same=False)
    if args.until:
        query = sanitize_query(f"{query} AND DOP=({args.start_year}-01-01/{args.until})")

    print("Web of Science Query:\n", query, "\n")

    try:
        records = fetch_wos_starter(query=query, api_key=args.api_key, db=args.db)
    except ValueError as err:
        print(f"[WARN] Primary query failed: {err}")
        print("[INFO] Retrying with expanded SAME syntax...")
        fallback_query = build_wos_query(args.start_year, args.end_year, expand_same=True)
        if args.until:
            fallback_query = sanitize_query(
                f"{fallback_query} AND DOP=({args.start_year}-01-01/{args.until})"
            )
        print("Fallback WoS Query:\n", fallback_query, "\n")
        records = fetch_wos_starter(query=fallback_query, api_key=args.api_key, db=args.db)

    df = pd.DataFrame(records)
    if not df.empty:
        df = df.drop_duplicates(subset=["uid"], keep="first").reset_index(drop=True)
        print("\nSummary by year:")
        print(df["year"].value_counts(dropna=False).sort_index().to_string())
        print("\nSummary by doc_types:")
        print(df["doc_types"].value_counts(dropna=False).head(10).to_string())

    save_excel_and_csv(df, Path(args.out))


if __name__ == "__main__":
    main()
