# Document Route

A local workbench for locating breach, damages and termination clauses in a supplier contract compilation.

Version **0.4.0**. This is a complete product slice, not a formal approval.

## What it does

- Batch-import up to 20 UTF-8 `.txt` / `.md` files, each up to 64 KiB; each file keeps its own `file_id`, including duplicate names.
- Track a file queue with parse status, page count, bytes and failure reason; partial failures still index successful files and can be retried per file.
- Paste a multi-page contract, one page per block separated by `---`.
- Build a page-level index and search for terms such as breach, damages or termination.
- See the file identity, file page, clause type, risk, source snippet and an `f1:P2` reference for every hit.
- Rules only index pages and produce candidate hits; a BYOK model selects the official review pages from candidates with exclusion reasons.\n- Run the core model route, then explain, generate and observe on the routed record.
- Keep the page text, hit, AI run, memo and export attached to one versioned record.

## Pages

`/` landing, `/app` workbench, `/app/sets` set list, `/app/sets/new` create, `/app/sets/{id}` detail, `/app/ai` audit, `/app/ai/runs/{id}` run, `/app/ai/pending/{id}` confirmation, `/app/settings/ai` model settings, `/app/settings` settings, `/app/me` local account, `/help` help.

## Run

```bash
python -m pip install -e ".[dev]"
python -m app.cli demo
python -m app.cli serve --port 8765
```

Data defaults to `data/document-route.db`; override with `DOCUMENT_ROUTE_DB` or `--db`.

## AI boundary

Local rules only build the page index and candidate hits; they never produce an official route. BYOK uses a user-supplied OpenAI-compatible endpoint; every request is previewed and confirmed, and the key is stored encrypted at rest. The model must select official review pages from candidates and explain every exclusion; page references and candidate coverage are validated before the record changes. The observe capability is a bounded four-step tool loop over `list_hits`, `page_detail`, `search_policy` and `finish`. Model output must be JSON and every page reference must exist in the current record.

## Test and evidence

```bash
python -m pytest tests -q
python scripts/ui_evidence.py --out ui-evidence
```

CI runs lint, pytest on Python 3.10 and 3.12, demo, wheel and Chromium UI evidence. Evidence uses a temporary SQLite database, a synthetic OpenAI-compatible server and a synthetic key; it never calls a real model.

## Limits

Page numbers follow per-file text pagination or paste order, not printed page numbers of an original PDF; no OCR is performed. A keyword hit is not a legal conclusion. This is a local single-user app with no login, team roles or remote sharing. Export includes contract text and run metadata, never the API key. The UI list caps at 500 rows and has not had a full WCAG or screen-reader audit.

Author: 罗之之 · GitHub @wushiyi105-jpg · 15071889700
