# Samvaad agent changelog

Every change to the Sarthi Restaurants agent on Samvaad: the instructions, variables or tools. Newest first.

Each version of the prompt is its own file in this folder: `v001_2026-12-03.md`, `v002_…`, and so on. The
highest number is what should be live in Samvaad.

How we work:
1. Copy the latest version to the next number with today's date, and make the change in the copy. Never edit an
   old version. (A change to variables or tools only gets an entry here, no new file.)
2. Add an entry below: what changed, why, and who.
3. Commit with a message that says what and why, and open a PR so the other person sees it.
4. Paste the new file into Samvaad, click **Commit** there, and write the Samvaad version in the entry.
5. A quick test call; note the result.

To see exactly what changed between two versions:
`git diff --no-index samvaad/instructions/v001_2026-12-03.md samvaad/instructions/v002_….md`

---

## v001 · 2026-12-03 · Petpooja release (by Rutvij)
File: [v001_2026-12-03.md](v001_2026-12-03.md) · Samvaad version: _fill in after Commit_

From [SAMVAAD_CHANGES.md](../../SAMVAAD_CHANGES.md).

- **Instructions, ORDER STATUS:** "where is my order / when will it come" calls `order_status` and answers in one or
  two short sentences in the guest's language; offers `request_callback` if the result says so or they need more help.
- **Instructions, STEP 4:** `remove_from_cart` uses the dish name as `@cart_summary` spells it and retries with the
  right name from the cart list.
- **Instructions, STEP 4:** new bullet. If a dish isn't available right now (switched off in Petpooja), say so in one
  sentence and offer something similar with `search_menu`.
- Already in place before today (no change): the RESTAURANT CLOSED block (`@store_open`, `@closed_message`).
- **Variables / tools:** `store_open`, `closed_message` saved by `start_call`; new `order_status` tool. _Tick when done._

This file starts from the prompt that was live on 3 Dec 2026; earlier changes aren't recorded.
