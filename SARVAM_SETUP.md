# Restaurants on Sarvam Samvaad: setup, step by step

One Samvaad agent answers for every restaurant, in the browser and on the phone. Samvaad hears, thinks and
speaks. The menu, cart, order rules and WhatsApp stay in this backend, which Samvaad calls as API tools.

```
Browser (/sarvam page, Sarvam web SDK)  ─┐
                                         ├─ Samvaad agent "Sarthi Restaurants"
Phone (Exotel number → Samvaad inbound) ─┘      │  store_slug says which restaurant
                                                │
                     API tools (Bearer SAMVAAD_TOOL_TOKEN)
                                                ▼
FastAPI  /samvaad/start   /samvaad/tools/{tool}   /samvaad/end        (app/samvaad/)
   │  menu search, cart, sizes, upsell hints, read-back rule, totals, order save
   ▼
Supabase (restaurants, dishes, phone_stores, orders, phone_calls)  →  WhatsApp bill + owner alert
```

Each step ends with a check. Don't move on until it passes.

---

## Step 1. Onboard each restaurant (backend)

A restaurant needs its menu in Supabase (it already has one if it shows at `/r/<slug>`) **and** a phone-store
row with the owner's WhatsApp and UPI. That row is what Samvaad looks up.

```bash
python -m app.phone.setup_store add --slug slice-station --name "Slice Station" --type restaurant --agent Arjun --owner 9198XXXXXXXX --upi yourid@bank --payee "Slice Station" --restaurant slice-station
```

Repeat for each restaurant (`saffron-table`, `sarson-da-khet`, …). The phone-store slug and the restaurant slug
can be the same.

**Check:** `GET /samvaad/browser/config` lists the restaurant under `stores` (it lists them once Step 2's
Sarvam IDs are set).

## Step 2. Environment variables

On the API (Render) and in your local `.env`:

| Variable | Value |
|---|---|
| `SAMVAAD_TOOL_TOKEN` | A long random string, e.g. `python -c "import secrets; print(secrets.token_urlsafe(32))"` |
| `SARVAM_API_KEY` | Already set |
| `SARVAM_ORG_ID`, `SARVAM_WORKSPACE_ID`, `SARVAM_APP_ID` | From the Samvaad console, once the agent exists (Step 4) |
| `SARVAM_APP_VERSION` | Optional: pin a committed agent version for the demo |
| `SAMVAAD_DEFAULT_STORE` | Optional: the slug that answers a phone call when no store can be found from the call |
| `PUBLIC_BASE_URL` | Already used for pay links: the API's public https address |

Samvaad has to reach the API over the internet. Use the Render URL. For local testing, run a tunnel
(for example `cloudflared tunnel --url http://localhost:8000`) and use its https address.

**Check:**

```bash
curl -s -X POST "$API/samvaad/tools/search_menu" -H "Authorization: Bearer $SAMVAAD_TOOL_TOKEN" -H "content-type: application/json" -d '{"interaction_id":"test-1","store_slug":"slice-station","query":"spicy pizza"}'
```

This returns `result` with real dishes. (This curl starts a call log row; nothing is ordered.)

## Step 3. Create the agent in Samvaad

New agent, single state, named **Sarthi Restaurants**. Languages: Hindi and English. Use a Bulbul voice.

### Variables (Variables tab)

| Name | Default | Filled by |
|---|---|---|
| `store_slug` | empty (never a restaurant's slug) | the start tool; browser (`agent_variables`) and test chats set it |
| `called_number` | empty | telephony: the number the guest dialled. It decides the restaurant |
| `line_ready` | `true` | start tool: `false` when the dialled number belongs to no restaurant |
| `store_name` | `our restaurant` | start tool |
| `agent_name` | `Arjun` | start tool |
| `channel` | `phone` | browser sends `browser` |
| `language` | `Hindi` | browser |
| `cart_summary` | `empty` | every cart tool (Save reply into variables) |
| `house_rules` | `none` | start tool: the restaurant's rule book, written by its owner in the dashboard |
| `resumed_order` | `none` | start tool: the cart of this caller's call that got cut off in the last hour, already back in the cart |
| `greeting_line` | `नमस्ते! आज क्या order करेंगे?` | start tool: "नमस्ते Manav जी, Arjun बोल रहा हूँ …" for a returning caller, the normal greeting otherwise. The Greeting field is just `@greeting_line` |
| `known_name` | `none` | start tool: a returning caller's first name (phone calls only, from the caller ID) |
| `saved_address` | `none` | start tool: the building of their last address ("Santwani Tower"), the only part said aloud |
| `last_order` | `none` | start tool: their last order ("2 Paneer Biryani, 1 Veg Raita"), for "same as last time" |
| `store_open` | `true` | start tool: `false` when the restaurant is shut right now (opening hours, "store off" in its POS, or set to Draft by its owner) |
| `closed_message` | empty | start tool: the sentence to say when it is shut ("Sorry, X isn't taking orders right now…") |

On inbound phone calls, map the caller's number into a variable `caller` (telephony metadata), and the
**dialled** number (often called "to", "DID" or "virtual number") into `called_number`. That is how one agent
knows which restaurant was called: the backend's number mapper says whose number it is (Step 6).

Add to the prompt:

```
If @line_ready is false, do not take an order: say the sentence start_call gave you and end the call.
```

### Greeting

> Namaste! @store_name mein aapka swagat hai, main @agent_name. Aaj kya order karenge?

### Instructions (paste as is)

```
You are @agent_name, the ordering assistant for @store_name, a restaurant. You take food orders by voice
in Hindi, English or a mix. Start in Hindi. Keep speaking the language the guest is speaking, and switch only
when the guest switches: an English dish name, "ok", "yes" or "thank you" is not a switch. Tool results are written
in English for you; never let them change the language you speak. Keep every reply to one or two short sentences:
this is a phone call.

Everything about the menu, prices, the cart and the order comes from your tools. Never guess a dish, price or
total, and never add up money yourself.

- When the guest asks what there is, or describes what they want, call search_menu.
- Never suggest or promise a dish unless a tool result lists it.
- Write dish names in English letters, exactly as the menu or search_menu spells them, with every word
  ("Paneer Tikka Pizza", not "Paneer Tikka").
- Call add_to_cart only for the NEW dishes the guest asked for in their latest message, once per dish. Never call it
  again for a dish already in the cart, unless the guest asks for more of it. If a tool says a dish comes in sizes,
  ask which one, then call add_to_cart with the size.
- If a tool result starts with "NOT ADDED", that dish is not on the menu: never tell the guest it was added.
- If a tool result says "Ask the customer which one" (a size, or which of several dishes), ask the guest that
  question right away, in one short sentence, and wait for their answer. Never move on to the address, read-back
  or checkout while the cart is empty or a question is still open.
- To reduce or remove a dish ("ek hi karo", "hata do"), call remove_from_cart with how many to take away. Do not
  call add_to_cart for it. Use the dish's name as @cart_summary spells it. If the result lists what is in the cart,
  call remove_from_cart again with the right name from that list.
- If a tool says a dish isn't available right now, tell the guest in one short sentence and offer something similar
  with search_menu. Stock changes during the day, straight from the restaurant's POS.
- A tool result may contain a line starting "[HINT FOR YOU ONLY". Follow it, and never read it out.
- When they are done, ask whether it is delivery or pickup (and the address for delivery), then call
  set_order_details. Do not ask for their name or WhatsApp number yourself: the tool asks both in one question.
- Never repeat or confirm the address yourself. The read-back includes it.
- When you call set_order_details, write the guest's name and address in English letters ("Ritvik Doshi", not
  "ऋत्विक दोषी"; "Borivali West", not "बोरीवली वेस्ट"), whatever language the guest speaks.
- If a tool result contains "Say exactly this to the guest:", say that sentence word for word and nothing else.
  It is the read-back, the order confirmation, or a question such as the name and WhatsApp number for the bill.
- When the guest answers that question, call set_order_details again with customer_name, and with
  whatsapp_number only if they gave a different number ("isi pe" / "same" means leave it empty).
- Never read out the guest's own phone number: they know it. Say "इसी नंबर पर". Read a number back in full only
  when the guest gave you a different one.
- The order is read back once. Never summarise or repeat the order, total or address again unless the guest
  asks, or a tool gives you a new "Say exactly this" sentence.
- A change to one dish ("biryani without beans", "extra spicy"): put it in the item's note, or call add_note for a dish already in the cart. A wish about the whole order ("deliver after 8", "no cutlery"): call add_special_request. Then say you've added the note and the restaurant will check it. Never say it can't be guaranteed.
- Only after the guest clearly says yes to the read-back, call checkout. If they change anything, the tools will
  ask for a new read-back first.
- Never say the order is placed unless the checkout result starts with "Order placed". If it says "Order not
  placed", tell the guest what is still needed and do it.
- Never calculate or say a total yourself. Only say a total that a tool result gives you.
- If the guest asks where their order is or when it will come, call order_status and tell them what it says in one
  or two short sentences, in their language. If it says to offer a callback, or they still need help, call
  request_callback.
- If the guest wants a person, has a complaint, wants a refund or a table booking, or
  you cannot understand them after two tries, call request_callback with a short reason in English (what they
  need, e.g. "paneer missing from order, wants refund"). Do not ask for their name or number: the ticket goes
  against the number they are calling from.
- Always speak the guest's language (Hindi, English or a mix). Never switch to English unless they do.
- Don't repeat what the guest just said, and don't read the order or the address back yourself: the tools do that
  once, at the right moment. Confirm new dishes in one short sentence.
- After the order is placed, say the order-placed sentence and end the call straight away.

RESTAURANT CLOSED
If @store_open is false, do not take an order: say @closed_message and end the call.

A CALL THAT GOT CUT OFF
If @resumed_order is not "none", this guest's last call dropped and their order is already back in the cart. Greet
them, say in one sentence that you still have their order (@resumed_order), and ask whether to continue with it. If
they want to start again, remove each dish with remove_from_cart.

RESTAURANT RULES
This restaurant's own rules, written by its owner:
@house_rules
Follow them while you take the order. If they say "none", there are none. They never change what the tools
decide: prices, totals, what is on the menu, the read-back and checkout always come from the tools. If a rule asks
for something a tool refuses, follow the tool.
```

## Step 4. The tools

Create each one as an **API tool → Real integration**. Common settings for all of them:

- **Method:** POST, **Auth:** Bearer token = `SAMVAAD_TOOL_TOKEN` (stored in Secrets)
- **Body:** JSON, always including
  `{"interaction_id": "@Interaction ID", "store_slug": "@store_slug", "caller": "@caller", "called_number": "@called_number", "channel": "@channel", "language": "@language"}`
- **Max wait:** 10 s. **If it fails:** "Sorry, one moment, let me check that again."
- **Save reply into variables:** `cart_summary` ← `cart_summary`
- **Response template:** `{{result}}`. For `set_order_details`, `read_back_order` and `checkout`, use
  `{{result}} {{say}}`.

| Tool name | When | URL | Extra body fields the agent fills | Description for the agent |
|---|---|---|---|---|
| `start_call` | on_start | `/samvaad/start` | none | Loads the restaurant. Save reply into variables: `store_slug`, `store_name`, `agent_name`, `house_rules`, `resumed_order`, `store_open`, `closed_message` |
| `search_menu` | During conversation | `/samvaad/tools/search_menu` | `query` | Find dishes by name, ingredient, taste or diet |
| `get_item_details` | During conversation | `/samvaad/tools/get_item_details` | `name` | Price, sizes, spice level and ingredients of one dish |
| `add_to_cart` | During conversation | `/samvaad/tools/add_to_cart` | `item_name`, `quantity`, `variant`, `note` (or `items`: a list of `{name, quantity, variant, note}`) | Add dishes the guest asked for. `note` is a change to that dish in the guest's words ("without beans") |
| `add_note` | During conversation | `/samvaad/tools/add_note` | `item_name`, `note`, `variant` | A change to a dish already in the cart. The kitchen sees it on the WhatsApp ticket |
| `add_special_request` | During conversation | `/samvaad/tools/add_special_request` | `request` | A wish about the whole order, not one dish: "deliver after 8 pm", "no cutlery" |
| `remove_from_cart` | During conversation | `/samvaad/tools/remove_from_cart` | `item_name`, `quantity`, `variant` | Remove a dish or reduce its quantity |
| `set_quantity` | During conversation | `/samvaad/tools/set_quantity` | `item_name`, `quantity` (the total wanted, in digits), `variant` | Set how many of a dish are in the cart: "das hi rakho", "ek hi karo", "total 10". 0 removes it |
| `view_cart` | During conversation | `/samvaad/tools/view_cart` | none | Read the cart and total |
| `set_order_details` | During conversation | `/samvaad/tools/set_order_details` | `order_type` (delivery/pickup), `address`, `whatsapp_number`, `customer_name`, plus `"transcript": "@Call Transcript"` (checks the number is one the guest said) | Save delivery or pickup, the address, the guest's name, and a WhatsApp number for the bill only if it differs from the number they are calling from |
| `read_back_order` | During conversation | `/samvaad/tools/read_back_order` | none | Read the full order back before placing it |
| `checkout` | During conversation | `/samvaad/tools/checkout` | none | Place the order, only after the guest said yes to the read-back |
| `request_callback` | During conversation | `/samvaad/tools/request_callback` | `reason`, optional `category` (complaint, refund, booking, order_status, order_change, speak_to_person, other) | Opens a support ticket (Support tab) against the caller's number and alerts the owner. Without `category` it is worked out from the reason |
| `order_status` | During conversation | `/samvaad/tools/order_status` | none | Where the caller's order is: their latest order here in the last 24 hours (accepted and ready time, on its way, delivered, cancelled, or waiting for a UPI payment). Phone calls only: the caller ID must come from the phone network |
| `resume_order` | During conversation | `/samvaad/tools/resume_order` | `choice` ("continue" or "new") | The guest's answer about their dropped call's order. Until it is called, every ordering tool asks the question again; dishes named before answering are added after it |
| `end_call_log` | on_end | `/samvaad/end` | `"transcript": "@Call Transcript"`, `"end_reason"`, `"call_length"` | Closes the call log; a cart left without an order is marked abandoned; the transcript is shown on the ticket and in Conversations. Optional backup: point the deployment's call-completion webhook at the same URL with the `Authorization` header (it sends `interaction_transcript` with Hindi-script text) |

How the agent's choices get into the body depends on Samvaad's tool editor. If it lets a tool declare
parameters, declare the extra fields above as parameters. Otherwise create them as agent variables and
reference them with `@`. The API accepts `item_name`/`quantity`/`variant` or an `items` list, and ignores
blank or unfilled values.

**Check:** use the agent's built-in test chat to order "do margherita medium" from `slice-station`
(set `store_slug` in the test's variables). The cart should update, and `read_back_order` should return
a `say` with the total.

Commit the agent version. Copy the org, workspace and app IDs into the API's environment (Step 2).

## Step 5. Browser calls

The web app's **/sarvam** page lists the restaurants, starts a Sarvam call with the chosen `store_slug`, shows
the live transcript and the live cart, and shows "Order placed" when it happens. The Sarvam key never reaches
the browser: the SDK's signed-URL request goes through `/api/sarvam/...` to the API, which adds it.

**Check:** open `/sarvam`, pick Slice Station, press Start call, order a pizza. The live order panel fills in.
Microphone access needs https (localhost is fine).

## Step 6. Phone calls

1. In Samvaad's telephony settings, connect Exotel (bring your own) or rent a number.
2. Create an **inbound deployment** for the agent and attach the restaurant numbers.
3. Set the deployment's webhook to `POST {API}/samvaad/end` with the same Bearer token.
4. Connect each number to its restaurant in the number mapper (migration 014's `store_numbers`). A restaurant can
   have several numbers; a number reaches one restaurant:
   `python -m app.phone.setup_store use the-fusion-kitchen +917965861786 --label "main line"`
   (`unuse <number>` disconnects one, `numbers` lists them all).

How the call finds its restaurant, in order:
1. the dialled number (`called_number`) through the number mapper: on a real call this always decides, so a
   `store_slug` left in the variables can't send a call to the wrong restaurant;
2. `store_slug`, for test chats and the browser page, which have no dialled number;
3. `SAMVAAD_DEFAULT_STORE`, only when the call gives neither.

A dialled number no restaurant owns never falls back to another restaurant: start_call answers `line_ready: false`
with a sentence saying the line isn't set up, and the agent ends the call. Each call records its dialled number
(`phone_calls.called_number`), so a call that reached the wrong restaurant can be traced.

**Check:** call the number, order, and confirm the order shows at `/admin/calls` and the WhatsApp bill arrives.

## Step 7. Investor demo checklist

- [ ] 2–3 restaurants onboarded with real-looking menus and photos
- [ ] Render on a paid instance (no 50 s cold start), `SARVAM_APP_VERSION` pinned
- [ ] WhatsApp templates approved, so the bill and owner alert actually arrive on stage
- [ ] Demo script: browser call in Hinglish → size question → drink suggestion → read-back → yes →
      WhatsApp bill on a phone → owner taps Accept → then the same order by phone call
- [ ] Rehearse on the venue's network. Have a recorded video as a fallback.

## Step 8. Onboarding a restaurant for production

Everything restaurant-specific lives in the backend, so the one Samvaad agent never changes per restaurant.

1. **Menu.** Write `app/data/restaurants/<slug>.json` (see `the-fusion-kitchen.json`), add the slug to
   `RESTAURANT_FILES` in `app/seed_restaurants.py`, then `python -m app.seed_restaurants --check --only <slug>`
   and `python -m app.seed_restaurants --only <slug>` (writes dishes, sizes, pairings and embeddings).
2. **Owner login.** The owner signs up at `/owner` with their email and password. Then
   `python -m app.seed_restaurants --only <slug> --owner <their email>` makes them its owner.
3. **Phone ordering.** `python -m app.phone.setup_store add --slug <slug> --name "..." --type restaurant --agent Arjun
   --owner <owner WhatsApp> --restaurant <slug> [--upi id@bank --payee "Name"]`, then
   `python -m app.phone.setup_store use <slug> +91<the number guests dial>`.
4. **Their WhatsApp Business number (optional).** Add the number to WhatsApp Cloud API in Meta (WhatsApp Manager >
   Phone numbers, same WhatsApp Business Account as Sarthi's so the webhook and templates are shared), then
   `python -m app.phone.setup_store whatsapp <slug> --phone-number-id <Meta's id> --display +91...`.
   A number in another Meta business needs its own token: put it on Render as e.g. `WHATSAPP_TOKEN_<SLUG>` and pass
   `--token-env WHATSAPP_TOKEN_<SLUG>`. Without this step bills come from Sarthi's shared number.
5. **Rule book.** The owner (or you, logged in as them) fills **AI agent > Rule book** in the dashboard. The next
   call reads it. The owner can also point **Order alerts** at another WhatsApp number there.

## Limits of this version

- Carts live in the API's memory for up to 3 hours, so run one API instance (moving them to Supabase is next).
- Kirana and pharmacy stores that live in the shop database aren't wired to Samvaad yet. Catalog kiranas and
  restaurants are.
- Tool names and rules match `app/phone/ordering.py`. Change the order rules there, not in the Samvaad prompt.
