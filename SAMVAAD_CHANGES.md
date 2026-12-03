# Samvaad changes, 3 Dec 2026 (Petpooja release)

What to change in the **Sarthi Restaurants** agent on Sarvam Samvaad after the Petpooja release
(`petpooja-integration` merged to `main`). About 15 minutes. The full reference stays in `SARVAM_SETUP.md`.

**Deploy the backend first.** The new `order_status` tool only exists once `main` is deployed on Render.

---

## What needs no change

These all work through the tools the agent already calls. Our tools reply with *"Say exactly this to the guest:
…"*, and the prompt already says to repeat those sentences word for word:

- **GST in the read-back** for restaurants connected to Petpooja ("…1,166 rupees including 56 rupees GST").
- **Pay first by UPI:** the order-placed sentence tells the guest to pay with the UPI ID on WhatsApp and reply DONE.
- **Dishes switched off in Petpooja:** they drop out of `search_menu`, and `add_to_cart` says "isn't available right now".
- **Restaurant closed** (opening hours, "store off" in Petpooja, or Draft): every ordering tool answers "NOT ADDED … store is closed" plus the sentence to say.
- **"Small" vs "Chote" removals** and "which one did you mean?" questions (covered by the existing "Ask the customer which one" rule).
- **Orders going to the kitchen's POS, its status updates, and the WhatsApp messages** to the guest: all on our server.

---

## Step 1. Variables tab: add two variables

| Name | Default | Filled by |
|---|---|---|
| `store_open` | `true` | `start_call` |
| `closed_message` | *(leave empty)* | `start_call` |

## Step 2. `start_call` tool: save two more fields

Open the **start_call** tool → **Save reply into variables**. Next to the existing ones (`store_slug`,
`store_name`, `agent_name`, `house_rules`, `resumed_order`), add:

- `store_open` ← `store_open`
- `closed_message` ← `closed_message`

## Step 3. New tool: `order_status`

Create it like the other tools (**API tool → Real integration**):

| Setting | Value |
|---|---|
| Name | `order_status` |
| When | During conversation |
| Method / URL | POST `https://<render-url>/samvaad/tools/order_status` |
| Auth | Bearer token = `SAMVAAD_TOOL_TOKEN` (the same secret as the other tools) |
| Body | The common body only: `{"interaction_id": "@Interaction ID", "store_slug": "@store_slug", "caller": "@caller", "called_number": "@called_number", "channel": "@channel", "language": "@language"}` |
| Extra fields the agent fills | none |
| Max wait | 10 s |
| If it fails | "Sorry, one moment, let me check that again." |
| Save reply into variables | `cart_summary` ← `cart_summary` |
| Response template | `{{result}}` |
| Description for the agent | Where the caller's order is: their latest order at this restaurant in the last 24 hours, from the number they are calling from. Use it when the guest asks about an order they already placed. |

What it answers, so the agent can tell the guest:
- Accepted, with the time it should be ready (from the kitchen's prep time)
- Ready for pickup, or on its way (with the rider's name and number when the POS sends them)
- Delivered, or cancelled (with the reason)
- Waiting for the guest's UPI payment (pay-first restaurants)
- No order from this number in the last 24 hours

It only works on **phone calls**, where the phone network vouches for the caller's number. A browser test call
gets "Orders can only be looked up on a phone call…", by design.

## Step 4. Instructions (the prompt): three edits

**Edit A.** Find this line:

```
- If the guest wants a person, has a complaint, wants a refund or a table booking, asks where their order is, or
  you cannot understand them after two tries, call request_callback with a short reason in English (what they
```

and replace those first two lines with the following (keep the rest of that rule as it is):

```
- If the guest asks where their order is or when it will come, call order_status and tell them what it says in one
  or two short sentences, in their language. If it says to offer a callback, or they still need help, call
  request_callback.
- If the guest wants a person, has a complaint, wants a refund or a table booking, or
  you cannot understand them after two tries, call request_callback with a short reason in English (what they
```

**Edit B.** Find this line:

```
- To reduce or remove a dish ("ek hi karo", "hata do"), call remove_from_cart with how many to take away. Do not
  call add_to_cart for it.
```

and replace it with:

```
- To reduce or remove a dish ("ek hi karo", "hata do"), call remove_from_cart with how many to take away. Do not
  call add_to_cart for it. Use the dish's name as @cart_summary spells it. If the result lists what is in the cart,
  call remove_from_cart again with the right name from that list.
- If a tool says a dish isn't available right now, tell the guest in one short sentence and offer something similar
  with search_menu. Stock changes during the day, straight from the restaurant's POS.
```

**Edit C.** Just above the line `A CALL THAT GOT CUT OFF`, add:

```
RESTAURANT CLOSED
If @store_open is false, do not take an order: say @closed_message and end the call.
```

## Step 5. Commit the agent version

Click **Commit** (or **Publish**) on the agent. Phone calls use the committed version only.

## Step 6. Test

On a **phone call** to a restaurant's number (not the browser test):

1. **Order status:** place a small order, wait a minute, call again and ask "mera order kahan hai?". The agent
   should say it's with the kitchen (or accepted, with a time).
2. **Removing by size word:** order "two small …" of a dish whose menu name starts with *Chote*, then say "only
   one". It should go to 1 without an error.
3. **Closed:** in the owner dashboard, set a test restaurant to **Draft** (Settings → Restaurant status) and call
   it. The agent should say it isn't taking orders and end the call. Set it back to **Live** afterwards.
4. **Not available:** switch a dish off in Petpooja (a restaurant connected to Petpooja), then ask for it. The
   agent should say it isn't available and suggest something else.

If something misbehaves, the owner dashboard → **Call log** shows the transcript, and **Orders & calls** shows
each order's Petpooja status.
