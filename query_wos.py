# run_my_wos_job.py
import sys, re
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import wos_starter_to_wos_excel as vendor  # Clarivate's example script, unchanged

def sanitize_query(q: str) -> str:
    return re.sub(r"\s+", " ", (q or "").strip())

def run():
    # Build a WoS Topic query (TS). TS searches Title + Abstract + Author Keywords.
    agentic_wos = r"""(
    "agentic AI" OR "AI agent*" OR "autonomous agent*" OR "LLM agent*" OR "multi?agent*" OR "LangGraph"
    )"""

    rag_wos = r"""(
    "retrieval-augmented generation" OR "retrieval augmented generation" OR
    "retrieval-augment* generation" OR "retrieval augment* generation" OR
    "RAG" SAME ("LLM" OR "language model*" OR "retrieval")
    )"""

    llm_wos = r"""(
    "large language model*" OR "LLM*" OR "foundation model*" OR
    "vision?language model*" OR "VLM*" OR "multimodal model*" OR "multimodal"
    )"""

    geo_wos = r"""(
    "geospatial" OR "GIS" OR "geographic information system*" OR "spatial data" OR
    "geoinformation" OR "geo-information" OR
    "geospatial knowledge graph*" OR "spatial knowledge graph*" OR
    "remote sensing" OR "earth observation" OR
    "satellite imag*" OR "aerial imag*" OR "LiDAR" OR "drone imag*"
    )"""

    #ts_clause = f"TS=(({agentic_wos} OR {rag_wos} OR {llm_wos}) AND {geo_wos})"
    ts_clause = f"TS=(({agentic_wos} OR {rag_wos}) AND {geo_wos})"
    base = 'PY=2020-2026 AND DT=(Article OR "Proceedings Paper")'
    final_query = sanitize_query(f"({ts_clause}) AND ({base})")

    api_key = os.getenv("WOS")


    argv = [
        "wos_starter_to_wos_excel_new.py",
        "-q", final_query,
        # Better: put your key in env STARTER_APIKEY; if not, uncomment next two:
        "-k", api_key,
        "--csv", "true",
        "--out", "wos_query_18.xlsx",
        # "--authors", "50",
    ]

    print("DEBUG final_query:", final_query)
    print("DEBUG argv:", argv)

    old = sys.argv
    try:
        sys.argv = argv
        vendor.main()
    finally:
        sys.argv = old

if __name__ == "__main__":
    run()