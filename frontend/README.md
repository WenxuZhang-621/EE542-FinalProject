# frontend/

Web UI for the PO follow-up assistant: TypeScript, Next.js 16, React 19, MUI 6.

**Status: every page uses the Python backend.** Orders, CSV imports, Gmail sync, follow-up
drafts, the playbook (with uploaded company rules), chat and evaluation all come from the
FastAPI app. Pages wait for the backend's first answer; only when it cannot be reached do they
show labelled sample data. Sign-in stores a demo profile in the browser; it does not authorize
a Gmail account. Against the online demo backend (`api/demo.py`) the profile menu offers
**Reset demo data** and the Gmail wording is dropped.

## Run

Needs Node.js 20.9.0 or newer and pnpm.

```bash
cd frontend
pnpm install
pnpm dev          # http://localhost:3100
```

`pnpm typecheck`, `pnpm lint` and `pnpm build` should all pass before a commit.

## Pages

| Route | What it shows |
|---|---|
| `/login`, `/signup` | Sign-in and sign-up. Front-end only for now: any email and password work, nothing is sent or stored except the profile in the browser. Every other page redirects here when signed out. |
| `/orders` | Counts, exceptions and every PO. **Import PO list** loads a CSV; **Sync inbox** opens the real Gmail connection, time-range and search-filter dialog. |
| `/orders/[po]` | One PO: key facts, timeline, the latest email, and the fields the LLM extracted from it. |
| `/settings/mailboxes` | Connect/reconnect Gmail, choose a default, sync one or all accounts, inspect last sync/errors, and disconnect. |
| `/follow-ups` | Follow-up emails drafted by the expediter clone, with the playbook rules and emails they cite. Approve, edit or reject; nothing is sent. |
| `/playbook` | What the clone copies from a senior expediter: the expert rules, memory (supplier emails, RAG) and writing style. **Add your rules** turns pasted text or a PDF / Word / .md / .txt policy into company rules after review. |
| `/evaluation` | Measured extraction accuracy and speed per run, the GPU vs API comparison, and exception detection. |
| chat (every page) | "Ask the expediter": answers show the tools used and cite their sources. |

## PO list import

CSV with these columns (common header spellings such as `PO Number` or `Qty` are mapped):

`po_number, supplier, supplier_email, item, quantity, unit_price, currency, sent_date, requested_ship_date`

Dates may be `YYYY-MM-DD` or `M/D/YYYY`. The preview marks each row as new, already tracked,
or skipped with the reason. A new PO with no supplier reply 2 or more business days after
`sent_date` is flagged **No reply**. Try it with `public/samples/po_list_sample.csv`; a blank
template is in `public/samples/po_list_template.csv`. Excel files are left to the Python
side (`ingest/po_import.py`, openpyxl).

## Python backend

`next.config.ts` forwards `/api/*` to the FastAPI app (`uvicorn api.main:app --port 8000`, see
`api/README.md`). On load `store.tsx` calls `GET /api/orders` and `GET /api/drafts` and shows a spinner until they
answer; if they fail the pages fall back to the bundled sample data and show a banner saying so.
`GET /api/demo` answers only on the online demo backend and switches on its reset and wording.

**Sync inbox → Read Gmail** always uses the configured Gmail account and model. It never
switches to sample answers when either service fails. Authorization, connection and extraction
errors appear in the dialog. Successful syncs show matching emails, newly processed messages,
changed orders and a completion time. Repeated syncs skip messages already processed.

Open the profile menu **Settings > Mailboxes**, or **Manage mailboxes** in the sync dialog.
Select **Connect Gmail**, continue to Google in a new tab, and grant read-only access.
The page polls for completion and restores a pending connection after refresh. You can
cancel a pending request, reconnect an account, change the default, or sync all accounts
sequentially. Sync results and original emails identify the mailbox. Disconnect preserves
existing orders and email history, and prevents further sync until the account is reconnected.

Set `GMAIL_QUERY=subject:M2-DEMO` in `.env` to default to the M2 test messages, or edit the
filter in the dialog. Connected accounts belong to one shared local workspace; changing
the demo login profile does not isolate accounts. Browser OAuth requires the backend on the
same computer. Requests run synchronously with a five-minute proxy timeout per mailbox.

### M3: drafts, PO-list guard, evaluation

- **Follow-ups** reads `GET /api/drafts`; Approve sends the edited body to `POST /api/drafts/{id}/approve` and shows the
  backend's reason when Gmail refuses. With the backend off, the bundled sample drafts are shown with a banner.
- **Order detail** has **Draft follow-up** for orders that need attention (`POST /api/orders/{po}/draft`).
- **Orders**: Sync inbox with an empty PO list shows "Import your PO list first" with a button; orders that only an
  email mentioned are listed under "Not in your PO list" and are not flagged; the import toast says how many rows
  were new and how many were completed from the PO list.
- **Evaluation** shows only measured runs (no placeholder numbers) and labels where each ran from the recorded `base_url`.

## Layout

```
src/app/(po)/           pages (orders, follow-ups, playbook, evaluation) and the shared layout
src/modules/po/data/    sample data and display helpers
src/modules/po/import.ts  CSV parsing, row checks, the no-reply rule
src/modules/po/store.tsx  live API state with a labelled offline sample fallback
src/modules/po/components/  nav bar, chat panel, import dialog, small shared pieces
public/samples/         sample and template PO lists
```
