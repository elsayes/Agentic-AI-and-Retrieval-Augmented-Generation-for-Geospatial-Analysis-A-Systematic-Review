import time
import requests, feedparser
import pandas as pd
from datetime import datetime
from urllib.parse import urlencode

# ------------------ CONFIG ------------------
BASE = "https://export.arxiv.org/api/query"
HEADERS = {"User-Agent": "Ziad/1.0 (ziad@example.com)"}  # polite UA
START = 0                   # initial offset
PAGE_SIZE = 50           # up to 2000 allowed; 500–1000 is a good balance
MAX_TOTAL = 30000           # practical per-query cap noted by arXiv
SLEEP_SEC = 3.5             # polite delay (arXiv asks for responsible use)
REQUEST_TIMEOUT = 90  # seconds
MAX_RETRIES = 5
BACKOFF = 2.0


SINCE = datetime(2020, 1, 1)

# ------------------ QUERY ------------------
"""
agentic = (
    '("agentic ai" OR "ai agent" OR "autonomous agent" OR "llm agent" '
    'OR "planner executor" OR "planner-executor")'
)
rag = '("retrieval augmented generation" OR "retrieval-augmented generation" OR rag)'
geo = '(geospatial OR GIS OR "spatial analysis" OR "remote sensing" OR "earth observation" OR "satellite imagery" OR cartography)'

search_query = f'all:(({agentic}) OR ({rag})) AND all:{geo}'


agentic = (
    '('
    '"agentic ai" OR "ai agent" OR "ai agents" OR "autonomous agent" OR "autonomous agents" OR '
    '"llm agent" OR "llm agents" OR "multi-agent" OR "multi agent" OR '
    '"tool-using agent" OR "tool using agent"'
    ')'
)

rag = (
    '('
    '"retrieval augmented generation" OR "retrieval-augmented generation" OR '
    '"knowledge-grounded generation"  OR '
    '"augmented retrieval" OR "vector search" OR "RAG"'
    ')'
)

llm = (
    '('
    '"large language model" OR "large language models" OR LLM OR LLMs OR '
    '"foundation model" OR "foundation models" OR '
    '"vision-language model" OR "vision language model" OR VLM OR VLMs OR '
    '"multimodal model" OR "multimodal models" OR multimodal'
    ')'
)

geo = (
    '('
    '"geospatial" OR "GIS" OR "geographic information system" OR "geographic information systems" OR '
    '"spatial data" OR "geoinformation" OR "geo-information" OR '
    '"geospatial knowledge graph" OR "geospatial knowledge graphs" OR '
    '"spatial knowledge graph" OR "spatial knowledge graphs" OR '
    '"remote sensing" OR "earth observation" OR "satellite image" OR "satellite images" OR '
    '"satellite imagery" OR "aerial image" OR "aerial images" OR "aerial imagery" OR '
    '"LiDAR" OR "drone image" OR "drone images" OR "drone imagery"'
    ')'
)

"""

def or_group(terms):
    """Return a parenthesized ' OR ' group with correct spacing."""
    return "(" + " OR ".join(terms) + ")"

agentic_terms = [
    '"agentic ai"', '"ai agent"', '"ai agents"', '"autonomous agent"', '"autonomous agents"',
    '"llm agent"', '"llm agents"', '"multi-agent"', '"multi agent"', '"LangGraph"'
]
rag_terms = [
    '"retrieval augmented generation"', '"retrieval-augmented generation"',
    '"knowledge-grounded generation"',
    '"augmented retrieval"', '"vector search"', '"RAG"'
]
geo_terms = [
    '"geospatial"', '"GIS"', '"geographic information system"', '"geographic information systems"',
    '"spatial data"', '"geoinformation"', '"geo-information"',
    '"geospatial knowledge graph"', '"geospatial knowledge graphs"',
    '"spatial knowledge graph"', '"spatial knowledge graphs"',
    '"remote sensing"', '"earth observation"', '"satellite image"', '"satellite images"',
    '"satellite imagery"', '"aerial image"', '"aerial images"', '"aerial imagery"', 'LiDAR',
    '"drone image"', '"drone images"', '"drone imagery"'
]

agentic = or_group(agentic_terms)
rag = or_group(rag_terms)
geo = or_group(geo_terms)



search_query = f'all:(({agentic}) OR ({rag})) AND all:{geo}'

def fetch_slice(start, page_size):
    params = {
        "search_query": search_query,
        "start": start,
        "max_results": page_size,
        # Optional: you can add sorting if you like:
        # "sortBy": "submittedDate",
        # "sortOrder": "descending"
    }
    url = f"{BASE}?{urlencode(params)}"
    r = requests.get(url, headers=HEADERS, timeout=REQUEST_TIMEOUT)
    r.raise_for_status()
    return feedparser.parse(r.text)

def to_row(entry):
    dt = datetime.strptime(entry.published, "%Y-%m-%dT%H:%M:%SZ")
    if dt < SINCE:
        return None
    # arXiv ID is at the end of entry.id URL
    arxiv_id = entry.id.rsplit("/", 1)[-1]
    return {
        "arxiv_id": arxiv_id,
        "title": entry.title,
        "authors": ", ".join(a.name for a in entry.authors),
        "published": dt.strftime("%Y-%m-%d"),
        "summary": entry.summary,
        "link": entry.link
    }

rows = []
seen_ids = set()
total_fetched = 0
start = START

while total_fetched < MAX_TOTAL:
    feed = fetch_slice(start, PAGE_SIZE)
    entries = feed.entries or []
    if not entries:
        break

    added = 0
    for e in entries:
        row = to_row(e)
        if row is None:
            continue
        if row["arxiv_id"] in seen_ids:
            continue
        seen_ids.add(row["arxiv_id"])
        rows.append(row)
        added += 1

    total_fetched += len(entries)
    start += PAGE_SIZE
    # Polite pause to respect arXiv guidance
    time.sleep(SLEEP_SEC)

    # Optional: stop early if you only care about since 2022 and you sorted ascending
    # but since we didn't sort, we just keep paging until entries run out.

print(f"Kept {len(rows)} unique results since 2022 (fetched {total_fetched} entries across pages).")

# --------------- EXPORT TO EXCEL ---------------
df = pd.DataFrame(rows)
out_path = r"arxiv_results_since_2020_9.xlsx"
df.to_excel(out_path, index=False, engine="openpyxl")
print(f"Saved to {out_path}")