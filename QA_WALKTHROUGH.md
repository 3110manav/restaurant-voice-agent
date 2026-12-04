# QA walkthrough: phone ordering with Kabir, on The Fusion Kitchen Sandbox

This is everything you need to test Sarthi's phone ordering: what it does, the links and logins, how to make a test
call from the browser and from a phone, where to check each result, and how to log what you find.

The scenarios you run and the place you record results are in one Google Sheet:
**[QA Test Cases: Phone Ordering, The Fusion Kitchen Sandbox](https://docs.google.com/spreadsheets/d/1TsHPsl0ORtEGg1-1GaTwKObIlA0jxy0NJqv9Xf0cWrU/edit)**
(tab **QA scenarios**).

---

## 1. Links and logins

> **For Rutvij:** fill in every `________` below before sharing this file. Nothing else in the document needs editing.

| What | Link / value |
|---|---|
| Web app (live) | `________` (e.g. `https://<site>`) |
| **Browser call page, Fusion Kitchen Sandbox** | `<web app>/sarvam?store=the-fusion-kitchen-sandbox` → `________` |
| **Owner login** | `<web app>/owner` → `________` |
| **Owner console, Fusion Kitchen Sandbox** | `<web app>/owner/9d77ab8e-8c26-41f5-a2af-99f942afdb72` → `________` |
| **Menu** (what Kabir can sell) | Owner console → **Menu** tab (sidebar, under Restaurant) |
| Petpooja sandbox panel | `________` · outlet "The Fusion Kitchen [51217]" (restID `f871uxkp`) |
| **Phone number to call Kabir** | `________` |
| WhatsApp business number (bills come from it) | `________` |
| Owner alerts go to | `________` (the sandbox's owner WhatsApp) |
| Test-case sheet | [Google Sheet](https://docs.google.com/spreadsheets/d/1TsHPsl0ORtEGg1-1GaTwKObIlA0jxy0NJqv9Xf0cWrU/edit) |
| Bug tracker | `________` |

### Credentials

| Login | Username / email | Password |
|---|---|---|
| Owner console (Fusion Kitchen Sandbox) | `________` | `________` |
| Petpooja sandbox panel | `________` | `________` |

Keep these to the QA team; don't paste them in the bug tracker or a chat.

---

## 2. What you're testing

A guest calls the restaurant. **Kabir**, our AI voice agent, takes the order in Hindi, English or Hinglish. The order
goes straight to the restaurant's billing system (**Petpooja**) as a KOT. The guest gets the bill on **WhatsApp** and
updates as the kitchen accepts and prepares it. The restaurant owner sees every call and order on the **owner
console**.

Everything runs on **The Fusion Kitchen Sandbox**: a test copy of the restaurant connected to Petpooja's test outlet,
so no real kitchen gets your orders.

### The flow

```
Guest calls (browser or phone)
   │
   ▼
Kabir greets: "नमस्ते, मैं कबीर बोल रहा हूँ, आज आप क्या ऑर्डर करेंगे?"
   │   guest orders dishes, changes quantities, asks questions
   ▼
Delivery or pickup? → address (delivery only)
   │
   ▼
Name and WhatsApp number for the bill
   │
   ▼
Read-back: every dish, delivery/pickup, the exact total → guest says "haan"
   │
   ▼
Order placed ──► KOT in Petpooja
             ──► WhatsApp bill to the guest
             ──► WhatsApp alert to the owner
             ──► order + call (with transcript) on the owner console
   │
   ▼
Kitchen works it in Petpooja: Accept → Food ready → Dispatched → Delivered
   │
   ▼
Guest gets a WhatsApp message at each step
   (pickup orders: "ready for pickup", never "on its way")
```

Things that are true on every call:
- The menu, prices and totals come only from the system. Kabir must never make up a dish, a price, a total, a
  delivery time or a discount.
- No order is placed without a read-back and a clear "haan" / "yes".
- The menu has 602 items from Petpooja (it's Petpooja's sample outlet, so it includes drinks, Navratri specials and
  more). What Petpooja switches off, Kabir can't sell.

---

## 3. Before you start (one time)

1. **Chrome on a laptop, with a headset.** Speakers cause echo that Kabir hears as you talking.
2. **WhatsApp.** Send your WhatsApp number to Rutvij so it's added to the test number's recipient list (it allows
   only 5 numbers). Then, from your phone, send "hi" to the WhatsApp business number above. Do this again if you
   haven't messaged it in 24 hours: WhatsApp drops a bill to anyone who hasn't.
3. **Log in to the owner console** (link and credentials in section 1). After logging in, open **The Fusion Kitchen
   Sandbox**. Bookmark the console.
4. **Log in to the Petpooja sandbox panel** and find the outlet "The Fusion Kitchen [51217]".
5. **Open the Google Sheet**, tab **QA scenarios**, and put your name in the Tester column of the rows you take.

---

## 4. Your first test call, from the browser (walkthrough)

Do this once end to end before starting the scenarios. It's scenario **S01**.

1. Open the **browser call page** link from section 1.
   - Check the address bar ends in `?store=the-fusion-kitchen-sandbox`, and the third button, **The Fusion
     Kitchen**, is highlighted. (Two buttons say "The Fusion Kitchen": the first is the real restaurant, which has no
     Petpooja. Always use the link, never pick from the buttons.)
2. Pick **Hindi** or **English** (the language Kabir starts in), then press **Start call**.
3. Chrome asks for the microphone: click **Allow**. (If you click Block, the page stays on "Connecting…". Allow the
   microphone in Chrome's address bar and reload.)
4. When it connects:
   - the timer starts,
   - a line under it shows **Samvaad agent version NN · Sarvam's latest committed**. Note the version number in your
     results. It tells us which version of Kabir you tested.
5. Kabir greets you. Check it's exactly: **"नमस्ते, मैं कबीर बोल रहा हूँ, आज आप क्या ऑर्डर करेंगे?"**
   (no restaurant name).
6. Say: **"Ek Paneer Tikka Pizza aur do Butter Naan."**
   - On the right, **Live order** shows the cart and **Tools called** shows each step Kabir took (search, add to
     cart…). Watch these: they show what the system really did, whatever Kabir says.
7. Kabir asks if you want anything else, then delivery or pickup. Say: **"Main khud le jaunga"** (pickup).
8. Kabir asks your name and WhatsApp number. Say both. In the browser Kabir always asks for the number: there's no
   caller number in a browser call.
9. Kabir reads the order back once: every dish, pickup, the total with GST. Check it against **Live order**.
   Say **"haan"**.
10. Kabir confirms. The page shows **Order placed**. Note the **6-letter order code** Kabir says (e.g. `V6ZUUY`).
11. Press **End call** if Kabir hasn't ended it.

Then check the results (section 6). That's one complete test.

---

## 5. Test calls from a phone

1. From your own mobile, call the **phone number** in section 1.
2. Everything from step 5 onwards is the same as the browser walkthrough, with these differences:
   - When Kabir asks for the bill number, it offers **"इसी नंबर पर भेज दूँ जिससे आप कॉल कर रहे हैं?"** without
     reading your number out. Saying "haan" sends the bill to the number you're calling from.
   - "Mera order kahan hai?" works: Kabir reads your latest order's status.
   - If a call drops mid-order and you call back within an hour, Kabir offers the earlier cart.
   - There's no Live order / Tools called panel. Check the owner console instead.
3. Phone-only scenarios are **P01–P08** in the sheet. For S01–S33, do them in the browser first, then repeat the P0
   ones on the phone.

---

## 6. Where to check each result

After every call, check these five things. A scenario passes only if all of its checks pass.

| # | Check | Where |
|---|---|---|
| 1 | The final cart is exactly what you asked for (dish, quantity, size, notes) | Live order panel (browser), the owner console's **Orders & calls**, the Petpooja KOT |
| 2 | One read-back before the order, and the order placed only after your "haan" | What you heard; the call's transcript |
| 3 | Every total Kabir said matches the system | Read-back vs owner console vs Petpooja vs the WhatsApp bill |
| 4 | KOT in Petpooja, bill to your WhatsApp, alert to the owner's WhatsApp | Petpooja panel, your phone, the owner's phone |
| 5 | The call is logged with its transcript | Owner console → **Call log** → the call → transcript |

### The owner console, tab by tab

| Tab | What to look at |
|---|---|
| **Orders & calls** | Each order: items, notes, total, pickup/delivery, status as the kitchen moves it |
| **Support** | Tickets Kabir opened (manager request, complaint, refund, table booking…): category, urgency, transcript |
| **Dropped carts** | Calls that ended with dishes in the cart but no order |
| **Call log** | Every call: time, length, outcome, and the transcript. Filter by outcome; change the day at the top |
| **Menu** | The 602 dishes Kabir can sell. A dish switched off in Petpooja shows as unavailable here within ~15 s |

### WhatsApp messages you should get

| When | Message |
|---|---|
| Order placed | Bill: "Hi <name>, this is Team Sarthi. We take phone orders for The Fusion Kitchen…" with the order code, items and total |
| Kitchen accepts | "Good news, <name>! The Fusion Kitchen has accepted your order …" |
| Food ready (**pickup only**) | "… is ready for pickup at The Fusion Kitchen" |
| Dispatched (**delivery only**) | "… is on its way to you" |
| Delivered | "Your order … has been delivered. Enjoy your meal…" |
| Rejected | "Sorry <name>, The Fusion Kitchen could not take your order … Reason: …" |

Every message must say **The Fusion Kitchen**, never "The Fusion Kitchen Sandbox".

---

## 7. Driving the kitchen in Petpooja

Some scenarios need you to act as the kitchen (S20–S25). In the Petpooja sandbox panel, outlet "The Fusion Kitchen
[51217]" (button names may differ slightly in Petpooja's screens):

| To test | Do this in Petpooja | Then check |
|---|---|---|
| Accept | Open the new online order → **Accept** | Guest gets "accepted"; console shows accepted |
| Food ready | **Food ready** / mark ready | Pickup: "ready for pickup". Delivery: no message |
| Dispatched | **Dispatch** | Delivery: "on its way". Pickup: no message |
| Delivered | **Delivered** | Guest gets "delivered, enjoy your meal" |
| Reject | **Reject** / cancel the order | Guest gets "could not take your order", with the reason |
| Dish out of stock | Switch the dish off (stock / availability), wait ~1 minute, then call and order it | Kabir says it isn't available and offers something similar |
| Store closed | Switch the outlet off / close the store, then call | No order taken; Kabir says it's closed |

Switch every dish and the store back on when you finish.

---

## 8. Running the scenarios

1. Take rows in the sheet's **QA scenarios** tab and put your name in **Tester**.
2. Read **How to run** and **Pass when** before calling. One scenario is usually one call. Some (S16, S26, S30) are a
   few short calls.
3. After the call, fill in **Result: browser** or **Result: phone** (Pass, Fail, Blocked, Not run, N/A), the
   **Date**, the **Order code / call time**, and **Bug ID / notes**.
4. Suggested order:
   1. S01–S04 (core orders): if these fail, stop and tell Rutvij.
   2. S05–S19 (quantities, changes, menu, address, number, read-back).
   3. S20–S25 (kitchen side; needs Petpooja).
   4. S26–S33 (support, language, audio, unusual callers, dashboard).
   5. P01–P08 on the phone.
   6. G01–G03 last: 30 scripted calls for the go-live score.
5. The **Summary** tab counts results as you go. **All 169 cases (reference)** is the detailed list behind the
   scenarios; the **Covers** column says which detailed cases each scenario includes.

### Priority

- **P0**: must pass before go-live.
- **P1**: should pass; a fail needs a decision.
- **P2**: note what happens; not a blocker.

---

## 9. Logging a bug

One row in the bug tracker per problem, with:
- the **order code** (or the call's time if there was no order),
- **browser or phone**, and the **Samvaad version** shown on the call page,
- **what you said** and **what Kabir said or did**, in Kabir's words if you can,
- what you **expected** (the scenario's "Pass when"),
- a screenshot of the Live order / Tools called panel if it shows the problem.

Put the bug ID in the sheet's **Bug ID / notes** column.

---

## 10. Browser call vs phone call

| | Browser | Phone |
|---|---|---|
| Caller's number | None | Your mobile number |
| Bill number | Kabir always asks for the digits | Kabir offers "इसी नंबर पर…" |
| "Mera order kahan hai?" | Can't look it up; Kabir offers a callback | Reads your order's status |
| Dropped call, then call back | Starts fresh | Kabir offers the earlier cart |
| Live order / Tools called panels | Yes | No (use the owner console) |
| Call log shows | A test call, with the number you gave | Your number (masked) and the number you dialled |

The browser-column behaviour is expected, not a bug (scenario S33).

---

## 11. Known issues: add to the existing bug, don't log a new one

- The call switches from Hindi to English after an English address or English digits (S27).
- Two adds of the same dish in one sentence ("do naan mere liye, do wife ke liye") count once (S07).
- Background noise can cut off the read-back (S29).
- "X hai?" for a dish not on the menu is answered "could mean…" (S10).
- Kabir sometimes suggests more than one drink or dessert at once (S11).
- Alcohol on the sandbox menu can be ordered (S13; a decision is pending).

## 12. By design: not bugs

- The greeting doesn't say the restaurant's name.
- The WhatsApp bill is always in English, whatever language the call was in.
- Kabir rounds the GST and total when speaking (e.g. "₹1,973"); the bill shows paise (₹1,972.95).
- Each browser call costs about ₹3.50 a minute. Keep calls focused and end them when done.

## 13. Go-live bar

QA is done when:
- **zero P0 scenarios fail**, and
- across G01–G03 (30 scripted calls) the final cart is exactly right in **≥ 98%** of simple, **≥ 93%** of medium
  and **≥ 85%** of complex orders, with **zero** orders placed without a "haan", **zero** made-up totals, and a
  read-back before every order.

---

## Appendix: for us, before handing over

- [ ] PR #45 merged and deployed (Render and the web app): pickup orders not told "on its way", messages say "The
      Fusion Kitchen", the version line on the call page
- [ ] **Alcohol**: decide whether Kabir may sell it (order V6ZUUY sold a Blue Lagoon cocktail); block it or tell QA
- [ ] **House rules**: copy the real store's (delivery area, ₹3,000 callback, Jain list) to the sandbox, or skip H01
- [ ] **Phone number**: confirm a call to it reaches the sandbox. Sarvam doesn't send the dialled number, so the
      phone deployment needs `store_slug = the-fusion-kitchen-sandbox` (P05 checks this)
- [ ] **Which Kabir QA tests**: commit in Samvaad the version you want tested (browser calls get the latest
      committed; Render has no version pinned since 4 Dec)
- [ ] Testers' WhatsApp numbers added to the test number (5 at most); owner alerts pointed at a tester's phone if
      QA should see them
- [ ] Owner console and Petpooja logins for each tester; every `________` in section 1 filled in
- [ ] Opening hours set if QA should test "outside hours"
      (`python -m app.phone.setup_store hours the-fusion-kitchen-sandbox "11:00-23:30"`); otherwise use Petpooja's
      store switch
- [ ] Old test orders cleared, or QA told to judge only orders from their start date
