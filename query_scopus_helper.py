import os, time, csv, sys
import requests

API_KEY = os.getenv("scopus")

BASE = "https://api.elsevier.com"
HEADERS = {
    "X-ELS-APIKey": API_KEY,
    "Accept": "application/json",
}



def scopus_search(query, view="COMPLETE", count=25, max_items=200000, subscriber=True, dedupe=True):
    """
    Cursor-paginated Scopus Search that avoids duplicate page fetches.
    Yields entries (optionally de-duplicated by EID).
    """
    first_url = f"{BASE}/content/search/scopus"
    params = {
        "query": query,
        "view": view,           # STANDARD or COMPLETE
        "count": count,         # up to 200
        "cursor": "*",          # start cursor
        "subscriber": str(bool(subscriber)).lower()
    }

    # We'll iteratively follow 'next' links.
    next_url = first_url
    next_params = params
    got = 0
    seen_eids = set()

    while next_url:
        r = requests.get(next_url, headers=HEADERS, params=next_params, timeout=60)
        if r.status_code == 429:
            _backoff_from_429(r)
            continue
        r.raise_for_status()
        data = r.json()
        results = data.get("search-results", {})
        entries = results.get("entry", []) or []

        for e in entries:
            if dedupe:
                eid = e.get("eid") or e.get("dc:identifier")
                if eid and eid in seen_eids:
                    continue
                if eid:
                    seen_eids.add(eid)
            yield e
            got += 1
            if got >= max_items:
                return

        # Find next link (if any)
        links = results.get("link", []) or []
        next_href = next((lnk.get("@href") for lnk in links if lnk.get("@ref") == "next"), None)

        # After the first page, we must follow the absolute next URL provided.
        # That URL already contains all necessary params & cursor; don't pass `params` again.
        next_url = next_href
        next_params = None  # prevent re-sending the original params accidentally


def save_csv(entries, path):
    entries = list(entries)
    if not entries:
        print("No results.")
        return
    # union of keys present (Scopus JSON entries may vary)
    keys = sorted({k for e in entries for k in e.keys()})
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        for e in entries:
            w.writerow(e)
    print(f"Saved {len(entries)} rows to {path}")

if __name__ == "__main__":
    query = """
    (
    (
        TITLE-ABS-KEY(
        "agentic ai" OR "ai agent*" OR "autonomous agent*" OR
        "llm agent*" OR "multi-agent" OR "multi agent" OR
        "tool-using agent" OR "tool using agent" OR "function calling" OR
        "ReAct" OR "AutoGen" OR "LangGraph" OR "toolformer" OR "autonomous GIS" OR
        "planner executor" OR "planner-executor" OR "tool use" OR "tool-use"
        )
        OR
        TITLE-ABS-KEY(
        "retrieval augmented generation" OR "retrieval-augmented generation" OR
        "knowledge-grounded generation" OR "augmented retrieval" OR
        "vector search" OR "RAG"
        )
    )
    AND
    TITLE-ABS-KEY(
        "geospatial" OR "GIS" OR "geographic information system*" OR
        "spatial data" OR "geoinformation" OR "geo-information" OR
        "geospatial knowledge graph*" OR "spatial knowledge graph*" OR
        "remote sensing" OR "earth observation" OR
        "satellite image*" OR "aerial image*" OR "LiDAR" OR
        "drone image*"
    )
    )
    AND PUBYEAR > 2019
    AND DOCTYPE(ar OR cp)
    AND SUBJAREA(COMP OR ENGI OR EART OR ENVI OR GEO)
    """

    entries = list(scopus_search(query, max_items=10000))
    save_csv(entries, "geo_agentic_2020_new.csv")