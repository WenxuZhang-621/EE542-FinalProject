# Online demo

The online demo runs the same app as `README.md` describes, adapted by `api/demo.py`:

- **Fictional data.** Three suppliers (Alder, Birch, Cedar) from `tests/samples/m3_history`.
  The order history is loaded at start; six newer supplier emails wait in a demo inbox
  until a visitor clicks **Sync inbox**, and the model reads them then.
- **Gmail is off.** Connecting a mailbox is refused, and approving a draft only marks it
  approved. Nothing is read from or saved to a real mailbox.
- **Shared.** Every visitor sees the same orders, drafts and uploaded company rules.
  **Reset demo data** in the profile menu (top right) loads the demo data again.
- **Limits.** Model calls (chat, drafts, sync, rule preview, reset) are capped per visitor
  and for the whole site: `DEMO_LIMIT_PER_CLIENT_HOUR` (40), `DEMO_LIMIT_SITE_HOUR` (150),
  `DEMO_LIMIT_SITE_DAY` (600). Above them the API answers 429.
- **Public.** Anyone with the address can open it. Sign-in is front-end only, so any email and
  password work (the main README gives a test account); the profile stays in the browser.

Architecture: Caddy (HTTPS) → `/api/*` to `uvicorn api.demo:app` on
127.0.0.1:8000, everything else to the Next.js standalone server on 127.0.0.1:3100.

## Run the demo locally

```bash
python -m api.demo seed                      # fictional data into data/ (empties it first)
uvicorn api.demo:app --port 8000
cd frontend && pnpm dev                      # http://localhost:3100
```

`seed` replaces `data/po.sqlite`, `data/emails.json` and `data/extractions.json`; use a
separate copy of the repository if those hold your own mailbox.

## Deploy to a server

Tested on AWS EC2 `t3.small` (2 GB memory), Ubuntu 24.04, 20 GB disk, with an Elastic IP.
The security group allows SSH (22) from your address only, and HTTP (80) and HTTPS (443)
from anywhere. The site address can be `<elastic-ip>.sslip.io`, which needs no domain.

1. Copy the code (from your laptop):

   ```bash
   deploy/deploy.sh ubuntu@<elastic-ip> path/to/key.pem
   ```

   Only the files Git would publish are copied (`git ls-files`), plus
   `data/eval_runs.jsonl` (accuracy runs on the fictional samples). `.env`,
   `credentials.json`, `token.json` and the rest of `data/` stay on your machine.

2. Set up the server once:

   ```bash
   ssh -i path/to/key.pem ubuntu@<elastic-ip>
   bash ~/po-assistant/deploy/setup_server.sh <elastic-ip>.sslip.io
   ```

   It adds 2 GB of swap (for `next build`), installs Python, Node.js (checked against
   nodejs.org's checksums), pnpm and Caddy, and writes the two systemd services and the
   Caddyfile.

3. Create `~/po-assistant/.env` on the server:

   ```bash
   LLM_API_KEY=sk-...
   LLM_MODEL=gpt-4o-mini
   DEMO_ORIGIN=https://<elastic-ip>.sslip.io
   ```

   `DEMO_ORIGIN` is the site's own address: rule uploads and other changes are only
   accepted from pages served there. The site is public, so set a monthly spending limit
   on the API key too.

4. Build and start (from your laptop):

   ```bash
   deploy/deploy.sh ubuntu@<elastic-ip> path/to/key.pem
   ```

   The first build seeds the demo data. Later runs of the same command deploy new code
   and keep the data; add `--reseed` as a third argument to load the demo data again.

Logs: `journalctl -u po-api -f`, `journalctl -u po-web -f`, `journalctl -u caddy -f`.

When the demo is no longer needed, terminate the instance and release the Elastic IP.
