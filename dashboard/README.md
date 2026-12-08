# dashboard/

SQLite storage and the Milestone 1 Streamlit page.

| File | What it does |
|---|---|
| `db.py` | The SQLite schema every module shares: purchase orders, events, extractions, exceptions, emails and mailboxes. `DB_PATH` in `.env` picks the file (default `data/po.sqlite`). |
| `ingest_result.py` | Loads `POExtraction` JSON into SQLite and records events such as a delay when the confirmed date is later than the original. |
| `app.py` | The Milestone 1 Streamlit page: PO list, status filter, delayed rows in red, history per order, and buttons to process the sample inbox and run the accuracy test. |

```bash
streamlit run dashboard/app.py          # http://localhost:8501
python dashboard/ingest_result.py --in data/extractions.json
```

The web app in `frontend/` (through `api/`) has replaced this page for everything after Milestone 1.
