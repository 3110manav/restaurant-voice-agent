# Samvaad agent changelog

Every change to the Sarthi Restaurants agent on Samvaad: the instructions, variables or tools. Newest first.

`v001_2026-12-03.md` is the full prompt as it was live on 3 Dec 2026. Every later file (`v002_…`, `v003_…`) holds
**only the changes** on top of the one before it: for each change, the section, the exact line to **Find**, and what
to **Replace** it with or **Add**, plus any tool or variable changes. The live prompt = v001 + every change file in
order. The highest number is what should be live in Samvaad.

How we work:
1. Write the next number with today's date, holding only the changes (section → find → replace/add). Never edit
   an old version, and never copy the full prompt into a new file. (A change to variables or tools only gets an
   entry here, no new file.)
2. Add an entry below: what changed, why, and who.
3. Review the diff, then commit with a message that says what and why, and open a PR so the other person sees it.
4. Make each change in Samvaad (draft), click **Commit** there, and write the Samvaad version in the entry.
5. A quick test call; note the result.

---

## v009 · 2026-12-24 · Fillers while the guest gives the address; "Pickup only today" (by Manav)
File: [v009_2026-12-24.md](v009_2026-12-24.md) · Samvaad version: _fill in after Commit_

**Why:** guests pause between parts of the address and the agent took the pause as the end. And owners need a day with
no delivery when there is no rider.

**Backend (run migration 032 first):** `phone_stores.delivery_off_on`, switched from the dashboard header ("Delivery &
pickup" / "Pickup only today"), back on by itself at 4 am. The first tool reply of the call has the agent say there is
no delivery today; `set_order_details` refuses a delivery; a regular isn't offered their saved address.

**Instructions:** two new bullets in STEP 5. **Tools / variables / greeting:** none.

---

## v008 · 2026-12-23 · A dropped order is offered on the next call again (by Rutvij)
File: [v008_2026-12-23.md](v008_2026-12-23.md) · Samvaad version: _fill in after Commit_

**Why:** two calls on 23 Dec: a Tiramisu order dropped before it was placed, and two minutes later "mera last order kar
do" got "I can't see your previous order". `start_call` doesn't run at the start of a call, so `resumed_order` was
always "none", and the prompt then told the agent to say it couldn't see the order.

**Backend (deploy first):** the dropped cart is looked for on the call's first tool call, so the greeting doesn't wait.
Before anything is added, the guest is asked whether to add both the old and the new order, or only the new one. A dish
repeated instead of an answer is no longer added twice.
Every call back (`request_callback` with `type` empty) now also sends the guest their reason and the restaurant's
number on WhatsApp (template `sarthi_restaurant_contact`): since v007 nothing used `type` "contact", so no guest got it.

**Instructions:** two edits. **Tools:** `resume_order`'s response template and the descriptions of its `choice` (adds "old") and of
`request_callback`'s `reason`, which the guest now reads.

---

## v007 · 2026-12-19 · No "one / two": the agent works out why the guest called (by Manav)
File: [v007_2026-12-19.md](v007_2026-12-19.md) · Samvaad version: _fill in after Commit_

**Why:** the "say one, say two" choice was an extra turn before every order. The agent now tells an order from
anything else on its own; anything else becomes a service request (ticket + the owner's WhatsApp), as
`request_callback` with `type` empty already does. Also follows the PR that makes the menu the only judge of what
sells: a refused Jain request ("NOT DONE") is never said as "note added", and recommendations lead with bestsellers.

**Greeting:** "How can I help you today?". **Instructions:** THE FIRST CHOICE replaced, five small edits. **Tools:** none.

---

## v006 · 2026-12-19 · Discount on phone orders (by Manav)
File: [v006_2026-12-19.md](v006_2026-12-19.md) · Samvaad version: _fill in after Commit_

**Why:** restaurants want a discount on phone orders: always on (Fusion Kitchen, 10%), or only when the guest asks.
A line in the house rules couldn't do it: the total, read-back and bill come from code.

**Backend (run migration 029 first):** `phone_stores.discount_mode` (off / always / on_ask) and `discount_percent`,
set on the dashboard. The read-back, the order's total, the WhatsApp bill and the Petpooja order all carry it. The
read-back says it once, as "your first order" or "for our regulars".

**Tools:** new `apply_offer` (only needed for "on_ask"). **Instructions:** one edit + an OFFERS paragraph.

---

## v005 · 2026-12-17 · "Say two" reaches the restaurant team (by Rutvij)
File: [v005_2026-12-17.md](v005_2026-12-17.md) · Samvaad version: _fill in after Commit_

**Why:** "two" in the greeting called `call_transfer`, which is switched off, so the guest heard that the transfer
failed. Now the agent asks the reason, the restaurant gets it on WhatsApp, and the guest gets a number to contact.

**Backend (run migration 027 first):**
- `request_callback` takes `type` and `whatsapp_number`. With `type` "contact" (the guest said two) it sends nothing without a reason, asks for the guest's number once if the call has none,
  and reads the contact number out to a guest who won't give theirs. Also a ticket on the Support tab.
- The contact number is the restaurant team's number (new, dashboard → AI agent), or the owner's if that is empty.
- WhatsApp templates `sarthi_restaurant_contact` (guest) and `sarthi_customer_request` (restaurant).
- With `type` empty it is the same call back as before (complaints, allergies and the rest).

**Tools:** two more fields and a new description on `request_callback`; three descriptions lose "Never promise".

**Instructions:** two edits (THE FIRST CHOICE, RESTAURANT CLOSED). The file is written for an agent with the Sarvam MCP
server, with a separate part for the PRD agent (which also needs v004 and the one/two greeting).

**Test after Commit:** see the end of the v005 file.

---

## v004 · 2026-12-17 · Notes without "can't guarantee" (by Rutvij)
File: [v004_2026-12-17.md](v004_2026-12-17.md) · Samvaad version: _fill in after Commit_

**Why:** order YDDASV (17 Dec, The Fusion Kitchen Sandbox). Asked for more paneer and less gravy, the agent said "I have
written in the notes … but I cannot guarantee that it will be exactly like that." The instructions told it to, and the
tools' "a request, not a promise" pushed the same way.

**Backend:** `add_note`, `add_special_request` and a dish added with a note now tell the agent to say "I've added the
note, the restaurant will check it" and never that it can't be guaranteed. Same wording rule for the chat waiter.
Notes themselves (cart, read-back, bill, kitchen ticket) are unchanged.

**Instructions:** three replaced lines and one new line (STEP 4 and EXAMPLES). The allergy rule is unchanged.

**Test after Commit:** see the end of the v004 file.

---

## v003 · 2026-12-04 · Demo bugs: repeats, language, greeting (by Rutvij)
File: [v003_2026-12-04.md](v003_2026-12-04.md) · Samvaad version: _fill in after Commit_

**Why:** the bug tracker's demo blockers from test calls on 2–3 Dec (B-001 to B-017).

**Backend (deploy to Render first):**
- B-001: the read-back says the building ("Modi Space Ganges"), not the first four words ("1902 A Wing Modi").
- B-001, B-002: a read-back after a change says only what changed and the new total ("ठीक है, 1 Chaas जोड़ दिया।
  अब कुल 890 रुपये।"). The address comes again only if it changed, the WhatsApp line only if the number changed.
  Asked to repeat, the agent gets the whole order.
- B-003: the same address sent again replies "NOT CHANGED … Never say it was updated".
- B-005: a dropped call's cart is offered in `greeting_line` itself, and `last_order` is "none" while it waits.
- B-007: building names come out of addresses said without commas ("1902 A Wing Modi Space Ganges opposite …").
- B-008: the drink-and-side suggestion tells the agent "all three" means one of each, never a quantity.
- B-011: our sentences switch language only after three tool calls in a row report another one (was two).
- B-016: an order skipped for Petpooja says why in the log.
- B-017: "the bill will come on WhatsApp in a minute", not "sent" (it is only queued at that moment).
- Tests: new cases at the end of `tests/test_samvaad.py`; 890 pass, 2 old LiveKit failures.

**Instructions:** seven find/replace edits (language, dropped call, view_cart, name question, address correction,
read-back after a change, "all three" example).

**Settings (Samvaad):**
- [ ] Greeting field = `@greeting_line` (B-004).
- [ ] Telephony: map `called_number` to the dialled number (B-006).
- [ ] Check the end reason of the call that ended at 2:16, silence timeout and max duration (B-009).

**Not in this version:** WhatsApp (B-014, B-015: Meta and Render settings), start hook speed (B-012), Fusion Kitchen
on Petpooja (B-016's real fix: the restaurant needs its Petpooja link).

**Test after Commit:** see the end of the v003 file.

---

## v002 · 2026-12-03 · Quantities and the bill's number (by Rutvij)
File: [v002_2026-12-03.md](v002_2026-12-03.md) · Samvaad version: _fill in after Commit_

**Why:** order ECJV95 (3 Dec, The Fusion Kitchen Sandbox). The guest said "Veg Fried Rice, quantity ten" once; the
agent said "ten added", but the kitchen got **11**. The quantity reached us as something other than a plain number,
was counted as 1, and the agent then sent 10 on top. In the same call speech-to-text heard the WhatsApp number with
11 digits; the agent dropped one itself and the bill was set to someone else's number.

**Backend (deploy to Render first; the instructions rely on it):**
- Quantities are read in any form: `10`, `"10.0"`, `"ten"`, `"das"`, `"दस"`, `"१०"`, `"10 plate"`, `"half dozen"`
  (`app/phone/quantity.py`). A quantity that is sent but can't be read ("a few", "10 or 12") is no longer guessed as
  1: the dish isn't added and the guest is asked how many. Left out entirely, it is still 1.
- A second add of the same dish within 5 seconds with another quantity replaces the first instead of adding to it
  (the LLM sends one reply's tool calls back to back; a guest's next request takes longer). The result says
  "CORRECTED: …".
- When a dish already in the cart gets more, the tool gives the sentence to say with the cart's real total ("Butter
  Naan अब कुल 5 हो गए। और कुछ?"), so the guest hears the count before the read-back.
- New tool `set_quantity`: sets a dish to the total the guest wants ("das hi rakho", "ek hi karo"); 0 removes it.
- `remove_from_cart` with an unreadable quantity asks how many instead of removing 1.
- `set_order_details` checks a WhatsApp number against what the guest said in `@Call Transcript`. A number the guest
  never said is sent back once with a sentence asking them to repeat it; the second answer is taken as is. Without a
  transcript nothing changes.
- Tests: `tests/test_quantity.py`, and new cases in `tests/test_samvaad.py` (a replay of ECJV95 included).

**Instructions (six find/replace edits on top of v001; exact text in the file):**
- STEP 3: quantity always in digits ("das" = 10); one add_to_cart per dish per reply, with the full quantity; never
  add again to fix a number. New result rule for "NOT ADDED, the quantity wasn't clear".
- STEP 4: changing how many of a dish uses `set_quantity` with the total; `remove_from_cart` only takes a dish off.
- STEP 5: pass the WhatsApp number's digits exactly as heard, never add, drop or fix a digit; on "NOT SAVED" ask again.
- EXAMPLES: "quantity das" and "total das chahiye".

**Tools (Samvaad → Tools):**
- [ ] New tool `set_quantity` (fields and cURL in the v002 file).
- [ ] `set_order_details`: add the body row `"transcript": "@Call Transcript"`.

**Test after Commit:** order "Veg Fried Rice, quantity das" → read-back says 10; then "nahi, total 12" → 12; give the
bill number with a digit missing → asked again.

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
