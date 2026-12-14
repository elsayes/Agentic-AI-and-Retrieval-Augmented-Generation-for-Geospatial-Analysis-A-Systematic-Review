"""
Scopus Literature Retrieval Script

Usage:
    python scopus_query.py
    python scopus_query.py --until 2026-11-30 --out scopus_results.xlsx
    python scopus_query.py --use-pybliometrics

Dependencies:
    pip install requests pandas openpyxl
    (optional: pip install pybliometrics if using --use-pybliometrics)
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
SCOPUS_SEARCH_URL = "https://api.elsevier.com/content/search/scopus"

ILLEGAL_EXCEL_RE = re.compile(r"[\x00-\x08\x0b-\x0c\x0e-\x1f]")


def build_scopus_query(
    start_year: int = 2022,
    end_year: int = 2027,
    orig_load_before: str | None = None,
) -> str:
    agentic_terms = (
        '"agentic AI" OR "AI agent*" OR "autonomous agent*" OR "LLM agent*" '
        'OR "multi-agent*" OR "multi agent*" OR "LangGraph" '
        'OR "tool-use" OR "tool use" OR "copilot"'
    )
    rag_terms = (
        '"retrieval-augmented generation" OR "retrieval augmented generation" '
        'OR "retrieval-augment* generation" OR "retrieval augment* generation" '
        'OR ("RAG" AND ("LLM" OR "language model*" OR "retrieval"))'
    )
    geo_terms = (
        '"geospatial" OR "GIS" OR "geographic information system*" '
        'OR "spatial data" OR "geoinformation" OR "geo-information" '
        'OR "geospatial knowledge graph*" OR "spatial knowledge graph*" '
        'OR "remote sensing" OR "earth observation" OR "satellite imag*" '
        'OR "aerial imag*" OR "LiDAR" OR "drone imag*"'
    )

    query = (
        f"TITLE-ABS-KEY((({agentic_terms}) OR ({rag_terms})) AND ({geo_terms})) "
        f"AND PUBYEAR > {start_year - 1} AND PUBYEAR < {end_year + 1} "
        f"AND LANGUAGE(english)"
    )
    if orig_load_before:
        query += f" AND ORIG-LOAD-DATE < {orig_load_before}"
    return re.sub(r"\s+", " ", query).strip()


def clean_excel_value(val: Any) -> Any:
    if isinstance(val, str):
        return ILLEGAL_EXCEL_RE.sub("", val)
    return val


def parse_rest_entry(entry: dict[str, Any]) -> dict[str, Any]:
    """Normalize a Scopus REST API search entry into a flat record."""
    cover_date = entry.get("prism:coverDate") or ""
    year = None
    if len(cover_date) >= 4 and cover_date[:4].isdigit():
        year = int(cover_date[:4])

    authors = ""
    if isinstance(entry.get("author"), list):
        names = [
            a.get("authname") or a.get("ce:indexed-name") or ""
            for a in entry["author"]
            if isinstance(a, dict)
        ]
        authors = "; ".join(n for n in names if n)
    if not authors:
        authors = entry.get("dc:creator") or ""

    # Extract Scopus web URL
    url = ""
    for link in entry.get("link") or []:
        if isinstance(link, dict) and link.get("@ref") == "scopus":
            url = link.get("@href") or ""
            break
    if not url:
        url = entry.get("prism:url") or ""

    scopus_id = (entry.get("dc:identifier") or "").replace("SCOPUS_ID:", "").strip()

    return {
        "source_db": "Scopus",
        "eid": entry.get("eid") or "",
        "scopus_id": scopus_id,
        "doi": entry.get("prism:doi") or "",
        "title": entry.get("dc:title") or "",
        "authors": authors,
        "year": year,
        "cover_date": cover_date,
        "venue": entry.get("prism:publicationName") or "",
        "aggregation_type": entry.get("prism:aggregationType") or "",
        "subtype": entry.get("subtypeDescription") or entry.get("subtype") or "",
        "volume": entry.get("prism:volume") or "",
        "issue": entry.get("prism:issueIdentifier") or "",
        "page_range": entry.get("prism:pageRange") or "",
        "issn": entry.get("prism:issn") or "",
        "eissn": entry.get("prism:eIssn") or "",
        "isbn": str(entry.get("prism:isbn") or ""),
        "cited_by_count": entry.get("citedby-count") or "",
        "open_access": entry.get("openaccessFlag") or "",
        "keywords": entry.get("authkeywords") or "",
        "abstract": entry.get("dc:description") or "",
        "url": url,
    }


def fetch_scopus_rest(
    query: str,
    api_key: str,
    inst_token: str | None = None,
    view: str = "COMPLETE",
    page_size: int = 25,
    delay: float = 0.25,
) -> list[dict[str, Any]]:
    """Fetch all Scopus records using cursor pagination via Elsevier REST API."""
    headers = {
        "X-ELS-APIKey": api_key,
        "Accept": "application/json",
    }
    if inst_token:
        headers["X-ELS-Insttoken"] = inst_token

    active_view = view
    use_cursor = active_view == "COMPLETE"
    cursor = "*"
    start = 0
    records: list[dict[str, Any]] = []
    total_results: int | None = None
    page_num = 0

    while True:
        params: dict[str, Any] = {
            "query": query,
            "view": active_view,
            "count": page_size,
        }
        if use_cursor:
            params["cursor"] = cursor
        else:
            params["start"] = start

        resp = requests.get(SCOPUS_SEARCH_URL, headers=headers, params=params, timeout=45)

        # Fallback from COMPLETE -> STANDARD if subscriber/institutional view is not entitled
        if resp.status_code in (401, 403) and active_view == "COMPLETE" and page_num == 0:
            print(
                "[WARN] Scopus COMPLETE view returned HTTP "
                f"{resp.status_code}. Falling back to STANDARD view with offset pagination."
            )
            active_view = "STANDARD"
            use_cursor = False
            continue

        # Fallback from cursor -> start offset if cursor is restricted
        if resp.status_code == 403 and use_cursor and "cursor" in resp.text.lower():
            print("[WARN] Cursor pagination restricted; switching to start-offset pagination.")
            use_cursor = False
            continue

        if resp.status_code == 429:
            retry_after = int(resp.headers.get("Retry-After", "5"))
            print(f"[WARN] Rate limited (HTTP 429). Sleeping {retry_after}s...")
            time.sleep(retry_after)
            continue

        if not resp.ok:
            raise RuntimeError(
                f"Scopus API error HTTP {resp.status_code}: {resp.text[:500]}"
            )

        payload = resp.json().get("search-results", {})
        if total_results is None:
            total_results = int(payload.get("opensearch:totalResults", 0))
            print(f"Scopus total reported hits (view={active_view}): {total_results}")
            if total_results == 0:
                break

        entries = payload.get("entry") or []
        if not entries or (len(entries) == 1 and entries[0].get("error")):
            break

        for entry in entries:
            if not entry.get("error"):
                records.append(parse_rest_entry(entry))

        page_num += 1
        print(f"  Fetched page {page_num}: {len(records)} / {total_results} records")

        if len(records) >= total_results:
            break
        if use_cursor:
            next_cursor = (payload.get("cursor") or {}).get("@next")
            if not next_cursor or next_cursor == cursor:
                break
            cursor = next_cursor
        else:
            start += len(entries)
            if start >= total_results or start >= 5000:
                break
        time.sleep(delay)

    return records


def fetch_scopus_pybliometrics(query: str, api_key: str, view: str = "COMPLETE") -> list[dict[str, Any]]:
    """Alternative fetcher using pybliometrics if installed and configured."""
    import pybliometrics
    from pybliometrics.scopus import ScopusSearch

    try:
        pybliometrics.scopus.init(keys=[api_key])
    except Exception:
        # Older pybliometrics versions rely on ~/.config/pybliometrics.cfg
        pass

    search = ScopusSearch(query, view=view, subscriber=(view == "COMPLETE"))
    results = search.results or []
    records = []
    for r in results:
        d = r._asdict()
        cover_date = str(d.get("coverDate") or "")
        year = int(cover_date[:4]) if len(cover_date) >= 4 and cover_date[:4].isdigit() else None
        records.append(
            {
                "source_db": "Scopus",
                "eid": d.get("eid") or "",
                "scopus_id": "",
                "doi": d.get("doi") or "",
                "title": d.get("title") or "",
                "authors": d.get("author_names") or d.get("creator") or "",
                "year": year,
                "cover_date": cover_date,
                "venue": d.get("publicationName") or "",
                "aggregation_type": d.get("aggregationType") or "",
                "subtype": d.get("subtypeDescription") or d.get("subtype") or "",
                "volume": d.get("volume") or "",
                "issue": d.get("issueIdentifier") or "",
                "page_range": d.get("pageRange") or "",
                "issn": d.get("issn") or "",
                "eissn": d.get("eIssn") or "",
                "isbn": "",
                "cited_by_count": d.get("citedby_count") or "",
                "open_access": d.get("openaccess") or "",
                "keywords": d.get("authkeywords") or "",
                "abstract": d.get("description") or "",
                "url": f"https://www.scopus.com/record/display.uri?eid={d.get('eid', '')}&origin=resultslist"
                if d.get("eid")
                else "",
            }
        )
    return records


def save_excel_and_csv(df: pd.DataFrame, out_xlsx: Path) -> None:
    """Save DataFrame to styled Excel (.xlsx) and companion CSV."""
    clean_df = df.copy()
    for col in clean_df.columns:
        clean_df[col] = clean_df[col].map(clean_excel_value)

    out_xlsx.parent.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(out_xlsx, engine="openpyxl") as writer:
        clean_df.to_excel(writer, sheet_name="Scopus_Results", index=False)
        ws = writer.sheets["Scopus_Results"]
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
    parser = argparse.ArgumentParser(description="Retrieve Scopus records for the systematic review.")
    parser.add_argument("--api-key", default=os.environ.get("SCOPUS_API_KEY", DEFAULT_API_KEY))
    parser.add_argument("--inst-token", default=os.environ.get("SCOPUS_INST_TOKEN"))
    parser.add_argument("--start-year", type=int, default=2022)
    parser.add_argument("--end-year", type=int, default=2027)
    parser.add_argument(
        "--orig-load-before",
        default="20261117",
        help="Scopus ORIG-LOAD-DATE upper bound (YYYYMMDD) to reproduce the Nov 2026 snapshot (pass '' for latest).",
    )
    parser.add_argument(
        "--until",
        default=None,
        help="Optional upper cutoff date (YYYY-MM-DD) applied to cover_date.",
    )
    parser.add_argument("--view", choices=["COMPLETE", "STANDARD"], default="COMPLETE")
    parser.add_argument("--use-pybliometrics", action="store_true")
    parser.add_argument("--out", default="scopus_results.xlsx")
    args = parser.parse_args()

    orig_load = args.orig_load_before.strip() if args.orig_load_before else None
    query = build_scopus_query(args.start_year, args.end_year, orig_load_before=orig_load)
    print("Scopus Query:\n", query, "\n")

    if args.use_pybliometrics:
        records = fetch_scopus_pybliometrics(query, args.api_key, view=args.view)
    else:
        records = fetch_scopus_rest(
            query=query,
            api_key=args.api_key,
            inst_token=args.inst_token,
            view=args.view,
        )

    df = pd.DataFrame(records)
    if not df.empty and args.until:
        before = len(df)
        # Keep rows whose cover_date is empty or <= cutoff date
        mask = (df["cover_date"].astype(str) == "") | (df["cover_date"].astype(str) <= args.until)
        df = df[mask].reset_index(drop=True)
        print(f"Applied --until {args.until}: {before} -> {len(df)} records")

    if not df.empty:
        df = df.drop_duplicates(subset=["eid"], keep="first").reset_index(drop=True)
        print("\nSummary by year:")
        print(df["year"].value_counts(dropna=False).sort_index().to_string())
        print("\nSummary by subtype:")
        print(df["subtype"].value_counts(dropna=False).head(10).to_string())

    save_excel_and_csv(df, Path(args.out))


if __name__ == "__main__":
    main()
