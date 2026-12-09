# Release checklist: develop → main (production)

Follow this every time `develop` is merged into `main`. `main` is production: Render runs the API from it, Vercel runs
the web app (`web/`). Feature branches are cut from `develop` and merged back into `develop` by PR; only a release PR
goes from `develop` to `main`.

The order matters: **database first, then code.** Every migration in this repo only adds tables and columns, so the
code that's live today keeps working once a migration has run, and the new code finds what it needs on its first
request.

Each release adds a section under [Releases](#releases) with its own migrations, settings and checks.

---

## 1. Before opening the release PR

- [ ] `develop` is green locally, from the repo root:
  ```bash
  .venv/bin/python -m pytest -q
  ```
  (Locally, 7 tests in `test_call_speech.py` / `test_worker_stores.py` fail only because the LiveKit Groq plugin
  isn't installed. Anything else failing blocks the release.)
- [ ] The web app type-checks:
  ```bash
  cd web && nvm use 22 && npx tsc --noEmit -p .
  ```
- [ ] Find what this release needs, compared with production:
  ```bash
  git fetch origin
  git diff --name-only origin/main origin/develop -- supabase/migrations   # new migrations
  git log --oneline origin/main..origin/develop                            # what's going out
  ```
- [ ] Read every new commit message: each one lists its own **migration**, **settings** and **checks**.
- [ ] Write this release's section under [Releases](#releases) (copy the template at the end).

## 2. Database (production Supabase), before merging

- [ ] Open the **production** Supabase project (the one Render's `SUPABASE_URL` points at, not the local or sandbox one).
- [ ] Note the time, so anything can be traced back to the release. Supabase keeps daily backups; on a plan with
      point-in-time recovery, this time is the restore point.
- [ ] Run each new migration in **SQL Editor → New query**, **in number order**, one at a time
      (`supabase/migrations/NNN_*.sql`: paste the whole file, Run).
      All migrations are written to be safe to run twice (`if not exists`, `on conflict do nothing`).
- [ ] Run the release's **check queries** and confirm the results.

## 3. Settings

- [ ] **Render** (API) → Environment: add or change the release's variables. Render redeploys when they're saved.
- [ ] **Vercel** (web) → Settings → Environment Variables: the same for the web app's variables, then redeploy.
- [ ] A changed `.env.example` in the release is the hint that a setting is new.

## 4. Merge and deploy

- [ ] Open the PR **`develop` → `main`**, titled `Release DD Mon YYYY`, with the release's section pasted in.
- [ ] Merge it once someone has reviewed it.
- [ ] **Render** builds from `main` (Dashboard → the API service → Events). If it isn't set to deploy automatically:
      **Manual Deploy → Deploy latest commit**.
- [ ] **Vercel** builds the production deployment from `main` (Deployments tab, wait for "Ready").
- [ ] The API is up:
  ```bash
  curl -s https://<render-api-url>/health
  ```
  should answer `{"status":"ok",...}`.

## 5. Samvaad (master agent)

- [ ] The master agent's tools point at the **Render URL**, never at an ngrok address (ngrok is only for the
      sandbox agent used in local testing).
- [ ] If the release changes the agent's prompt or tools (`samvaad/instructions/vNNN.md`), apply it to the master
      agent and **commit** a new version. A draft is never used by calls.

## 6. Check production (smoke test)

- [ ] One browser call on the live site's `/sarvam` with a real order (a cheap veg dish); the order reaches the
      restaurant as usual (WhatsApp, Petpooja for stores on it).
- [ ] The release's own checks (its section below).
- [ ] Render logs show no new errors in the first 15 minutes (Render → Logs, search `ERROR` / `Traceback`).

## 7. If something is wrong (rollback)

- **Code:** Render → the API service → Events → the previous deploy → **Rollback**. Vercel → Deployments → the
  previous production deployment → **Promote to Production**. Then revert the merge on `main` by PR, so the next
  deploy doesn't bring it back.
- **Database:** usually leave it. A migration only adds things, and the old code ignores them. Run a release's
  `supabase/rollback/NNN_*_down.sql` only if the migration itself is the problem: it deletes that migration's
  tables and columns **with their data**.

---

## Releases

### Call cost (branch `9_dec_integration`, December 2026)

What it does: each call's cost to Sarthi is worked out and stored from the minutes Samvaad reports at the end of the
call: agent minutes × rate, plus telephony 30-second pulses × rate on a phone call (a browser call has no telephony).
GST is not included. The rates live in the new `call_pricing` table, so a price change is a database edit, not a
deploy. `/admin/calls` becomes the call-cost report (order ID, seconds, breakdown, totals per restaurant); Sarthi HQ
also see the cost in the owner Call log. Restaurant owners never see it.

**Migration**
- [ ] `supabase/migrations/021_call_cost.sql`: creates `call_pricing` with the 5 plans from the Call Cost Calculator
      sheet (pay as you go active: ₹3.50 a minute, ₹0.20 a 30-second pulse), and adds the cost columns to
      `phone_calls` (`channel`, `call_seconds`, `billed_minutes`, `agent_cost`, `telephony_pulses`,
      `telephony_cost`, `total_cost`, `pricing`).
- Rollback, only if needed: `supabase/rollback/021_call_cost_down.sql`.

**Check queries** (SQL Editor, production):
```sql
select plan, agent_rate_per_min, telephony_pulse_seconds, telephony_rate_per_pulse, is_active
from call_pricing order by agent_rate_per_min desc;
-- 5 rows; only pay_as_you_go has is_active = true

select count(*) from information_schema.columns
where table_name = 'phone_calls'
  and column_name in ('channel','call_seconds','billed_minutes','agent_cost',
                      'telephony_pulses','telephony_cost','total_cost','pricing');
-- 8
```

**Settings**
- [ ] Render: `ADMIN_API_KEY` (generate with `openssl rand -hex 24`) if it isn't set yet. Without it
      `/admin/calls` shows "Set ADMIN_API_KEY on the API". Keep the key private: the page shows what calls cost.
- [ ] Render: `SARVAM_APP_ID` stays the **master** agent. (Locally, `.env` uses the Kabir sandbox agent.)
- No Vercel change.

**Samvaad**: no prompt or tool change.

**Checks after deploy**
- [ ] On the live `/sarvam`, during a call the clock shows the cost (agent only for a browser call, e.g. 1:23 →
      ₹7.00) with "If this were a phone call" underneath (₹7.60). It must not say "cost: waiting for rates".
- [ ] After the call, `/admin/calls` (enter the admin key): the call shows with its order ID, seconds and cost, and
      the restaurant's row in the summary adds it up. Calls before 9 Dec are not shown.
- [ ] Owner console as Sarthi HQ → a restaurant → Call log: each call shows its cost. Logged in as the restaurant's
      owner: no cost anywhere.
- [ ] To change a price later: edit the active row in `call_pricing`; new calls use it within a minute. Each priced
      call keeps the rates it was priced with (`phone_calls.pricing`).

---

### Template for the next release

```markdown
### <name> (branch `<branch>`, <date>)

What it does: ...

**Migration**
- [ ] `supabase/migrations/NNN_<name>.sql`: ...
- Rollback, only if needed: `supabase/rollback/NNN_<name>_down.sql`

**Check queries**: ...

**Settings**: Render ... / Vercel ...

**Samvaad**: none / apply vNNN to the master agent and commit

**Checks after deploy**: ...
```
