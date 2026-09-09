

import csv
import requests
import re
import time

API_KEY = os.getenv("scopus")
BASE = "https://api.elsevier.com"
HEADERS = {
    "X-ELS-APIKey": API_KEY,
    "Accept": "application/json",
}

def backoff_from_429(response):
    retry_after = int(response.headers.get("Retry-After", 5))
    print(f"Rate limited. Sleeping {retry_after}s")
    time.sleep(retry_after)

def clean_text(text):
    if not text:
        return ""
    text = re.sub(r"<[^>]+>", " ", text)  # remove HTML
    return " ".join(text.split())

def extract_abstract(entry):
    return clean_text(entry.get("dc:description"))

def scopus_search(
    query,
    view="COMPLETE",
    count=100,
    max_items=100000,
    subscriber=True,
    dedupe=True,
):
    """
    Cursor‑based Scopus Search.
    Returns entries with abstracts if view=COMPLETE and key is subscriber.
    """
    url = f"{BASE}/content/search/scopus"
    params = {
        "query": query,
        "view": view,
        "count": count,
        "cursor": "*",
        "subscriber": str(bool(subscriber)).lower(),
    }

    seen_eids = set()
    fetched = 0

    while url:
        r = requests.get(url, headers=HEADERS, params=params, timeout=60)

        if r.status_code == 429:
            backoff_from_429(r)
            continue

        r.raise_for_status()
        data = r.json()
        results = data.get("search-results", {})
        entries = results.get("entry", []) or []

        for e in entries:
            eid = e.get("eid") or e.get("dc:identifier")

            if dedupe and eid in seen_eids:
                continue
            if eid:
                seen_eids.add(eid)

            e["abstract"] = extract_abstract(e)
            e.pop("dc:description", None)

            yield e
            fetched += 1
            if fetched >= max_items:
                return

        next_link = next(
            (l["@href"] for l in results.get("link", []) if l.get("@ref") == "next"),
            None,
        )

        url = next_link
        params = None 

def save_csv(entries, path):
    entries = list(entries)
    if not entries:
        print("No results.")
        return

    keys = sorted({k for e in entries for k in e})
    with open(path, "w", newline="", encoding="utf‑8") as f:
        writer = csv.DictWriter(f, fieldnames=keys)
        writer.writeheader()
        writer.writerows(entries)

    print(f"Saved {len(entries)} records to {path}")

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
        "vector search" OR RAG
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

    entries = scopus_search(
        query=query,
        view="COMPLETE",    
        count=100,
        max_items=100000,
        subscriber=True,
    )

    save_csv(entries, "geo_agentic_abstracts.csv")