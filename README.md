> **Agentic AI, RAG, and Hybrid Models for Geospatial Analysis: A Systematic Review**  
> Ziad Elsayes, Hartwig H. Hochmair, and Zhe Jiang  
---

## Repository Contents

| File | Description |
| :--- | :--- |
| `literature_review.xlsx` | final included studies (`n = 505`), and summary tables matching all manuscript figures and tables. |
| `scopus_query.py` | Scopus Search API retrieval script (publication years 2022–2027; `n = 1,223`). |
| `wos_query.py` | Clarivate Web of Science Starter API v1 retrieval script (publication years 2022–2027; `n = 170`). |
| `arxiv_query.py` | arXiv Atom API paginated retrieval and exact query verification script (`2022–2026`; `n = 288`). |
---

## Systematic Review Summary (`n = 505`)

### PRISMA Selection Funnel
1. **Initial identification across three databases**: `1,681` records (`1,223` Scopus, `170` Web of Science, `288` arXiv)
2. **Cross-database deduplication**: `1,395` unique records (`−286` duplicates)
3. **Prefiltering (non-research stubs & acronym collisions)**: `1,208` records (`−187` excluded)
4. **Automated title and abstract screening**: `701` records (`−507` ABM-only/off-topic excluded)
5. **Methodological assessment and verification**: **`505` final included studies** (`−196` excluded)

### Final Corpus Breakdown
- **By AI Architecture**:
  - **Agentic AI only**: `257` (`50.9%`)
  - **RAG only**: `125` (`24.8%`)
  - **Hybrid Agentic AI + RAG**: `123` (`24.4%`)
- **By Publication Type**:
  - **Journal articles**: `215` (`42.6%`)
  - **Conference papers**: `184` (`36.4%`)
  - **Preprints**: `106` (`21.0%`)

### Requirements
Python 3.10+ with the following packages:

```bash
pip install requests feedparser pandas openpyxl matplotlib pillow
```


## Citation

If you use this dataset or code in your research, please cite:

```bibtex
@article{elsayes2026agentic,
  title   = {Agentic AI, RAG, and Hybrid Models for Geospatial Analysis: A Systematic Review},
  author  = {Elsayes, Ziad and Hochmair, Hartwig H. and Jiang, Zhe},
  journal = {International Journal of Digital Earth},
  year    = {2026},
  note    = {Submitted manuscript}
}
```

---

## License

The code and curated literature metadata in this repository are shared for research reproducibility. Bibliographic metadata remain subject to the respective terms of Scopus (Elsevier), Web of Science (Clarivate), and arXiv.
