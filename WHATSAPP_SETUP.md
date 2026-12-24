# WhatsApp setup (Sarthi's number)

Sarthi's own WhatsApp number is the go-between for every restaurant that takes phone orders through Sarthi:

- **After a call** it sends the guest the bill as *Team Sarthi*, on the restaurant's behalf.
- **While the order is in progress** it sends each step the kitchen reports through the POS: accepted, ready for pickup, on its way, delivered (with a Google review link), cancelled.
- **Pay-first restaurants:** the bill carries the UPI ID and asks the guest to reply **DONE**. Sarthi thanks them and asks the owner to check the payment and accept.
- **Any other message** to the number gets the concierge: a tap-to-choose list of restaurants, and the number to call.

Code: `app/phone/journey.py` (journey messages), `app/whatsapp/concierge.py` (messages to Sarthi's number), `app/whatsapp/template_defs.py` (template wording), `app/whatsapp_templates.py` (submits templates to Meta).

## Which number is which (decided 24 Dec 2026)

Templates belong to a WhatsApp Business Account, not to one number: every number in an account can send them.
So restaurants and pharmacies live in separate accounts, and each server points at one number.

| Account (WABA ID) | Number | Phone number ID | Used for |
|---|---|---|---|
| **Restaurant Agent** (2893488351051548) | +1 555-849-7312 (live number) | 1501245596404451 | **Every restaurant, on dev**: bills, status updates, owner alerts, the concierge |
| **Restaurant Agent** (2893488351051548) | +91 83569 74862 | 1567232076463285 | **Every restaurant, on prod** |
| **Pharmacy Agent** (1161961646760138) | +1 555-302-2349 (live number) | 1472650219271120 | **Care Plus Medicals' own number, on dev** (`store_channels`) |
| Pharmacy Agent | a real number, later | | Pharmacies on prod |
| Test Messaging Account (1474611477886695) | +1 555-617-6465 | 1479772211876422 | **Not used any more** (dev Render pointed here until 24 Dec) |

- Restaurant Agent holds every template (`python -m app.whatsapp_templates --status`).
- Pharmacy Agent holds only the six a store's own number sends:
  `python -m app.whatsapp_templates --waba-id 1161961646760138 --submit --only pharmacy`.
- A restaurant number is never put in `store_channels`: the webhook matches `store_channels` first, so a store row on
  the shared number takes its messages away from the concierge (this is how 7312 ended up answering as Care Plus).

---

## To do now (24 Dec 2026)

The Sarthi business has **three** messaging accounts (WABAs). Only two are used:

| Account | WABA ID | Numbers in it | Use it for |
|---|---|---|---|
| **Restaurant Agent** | `2893488351051548` | +1 555-849-7312 (`1501245596404451`), +91 83569 74862 (`1567232076463285`) | **All restaurants, dev and prod** |
| **Pharmacy Agent** | `1161961646760138` | +1 555-302-2349 (`1472650219271120`) | **Pharmacies** (Care Plus on dev) |
| Test Messaging Account | `1474611477886695` | +1 555-617-6465 (`1479772211876422`) | **Nothing. Stop using it** (dev pointed here until 24 Dec) |

Restaurants never use the pharmacy account and pharmacies never use the restaurant account. The pharmacy account is
not set in any variable: a pharmacy's number is in its `store_channels` row.

**Dev Render (API service), change:**
- [ ] `WHATSAPP_WABA_ID`: `1474611477886695` → **`2893488351051548`**
- [ ] `WHATSAPP_PHONE_NUMBER_ID` → **`1501245596404451`** (7312)
- [ ] `WHATSAPP_DISPLAY_NUMBER` → **`+1 555-849-7312`**
- [ ] `WHATSAPP_BILL_V3` → **`1`**
- [ ] `WHATSAPP_PHARMACY_TOKEN` → the same value as `WHATSAPP_ACCESS_TOKEN`
- [ ] `GROQ_API_KEY` → a new key, and/or top up Sarvam credits (the pharmacy bot's AI)
- [ ] `WEB_PUSH_PUBLIC_KEY`, `WEB_PUSH_PRIVATE_KEY`, `WEB_PUSH_SUBJECT` (order alarms on phones)
- [ ] Redeploy

**Prod Render (API service), set:**
- [ ] `WHATSAPP_WABA_ID` → **`2893488351051548`**
- [ ] `WHATSAPP_PHONE_NUMBER_ID` → **`1567232076463285`** (+91 83569 74862)
- [ ] `WHATSAPP_DISPLAY_NUMBER` → **`+91 83569 74862`**
- [ ] `WHATSAPP_JOURNEY_TEMPLATES` → `1`, `WHATSAPP_BILL_V3` → `1`
- [ ] `WEB_PUSH_*`: a new pair, not dev's
- [ ] On prod's database, `select phone_number_id from store_channels;` must not list `1567232076463285`
- [ ] Redeploy

**Meta, once:**
- [ ] System user (Business Settings → Users → System users): assigned **Restaurant Agent** and **Pharmacy Agent**,
      full control. The existing token keeps working; no new token needed if both are assigned.
- [ ] Subscribe webhooks **on** for Restaurant Agent (already on) and **Pharmacy Agent** (off): developers.facebook.com
      → app → WhatsApp → API Setup → "Register your WhatsApp phone number".
- [ ] **Display name "Sarthi AI" approved** on 7312, 2349 and +91 83569 74862 (all *Pending review* on 24 Dec).
      Until then these numbers can't deliver messages (error 131037). WhatsApp Manager → Phone numbers → the number →
      Profile shows the status; if it is rejected, change the name there and it is reviewed again.
- [ ] +91 83569 74862: its code verification shows *Expired*. Verify it again (WhatsApp Manager → Phone numbers)
      before prod uses it.
- [ ] Pharmacy templates (6) in Pharmacy Agent: submitted 24 Dec, wait for *Approved*.

**Already done:** every restaurant template (22, v3 included) is approved in Restaurant Agent; Care Plus moved to
2349 on dev's database; the local `.env` uses 7312.

**Later, before real customers:** payment method in WhatsApp Manager; app mode Live; a real pharmacy number in the
Pharmacy Agent account; check whether Meta filed `sarthi_order_delivered_review_v2` as Marketing (it costs more).

---

## 1. Meta Business Suite (business.facebook.com)

1. **Business verification:** Settings → Business info → *Start verification*. Upload GST or PAN. Needed for a real number's display name and higher sending limits.
2. **Payment method:** WhatsApp Manager → *Payment settings* → add a card.
3. **Phone number (production):** WhatsApp Manager → *Phone numbers* → *Add phone number*. Use a number that isn't on the WhatsApp app. Set the display name ("Sarthi") and verify by SMS or call.
   The free number on API Setup's "Try it out" (ours: 6465) is a test number: it only messages the up-to-5 numbers under "To". A +1 555 number added under *Phone numbers* (7312, 2349) is a live number with no such list, but it delivers nothing until its display name is approved.
4. **Templates:** WhatsApp Manager → *Message templates*. After submission, each shows Pending → Approved (or Rejected, with a reason).

## 2. Developer portal (developers.facebook.com → My Apps → your app)

1. **WhatsApp → API Setup**
   - Copy the **Phone number ID** → `WHATSAPP_PHONE_NUMBER_ID`.
   - Copy the **WhatsApp Business Account ID** → `WHATSAPP_WABA_ID`.
   - Under **To**, add the phone numbers you'll test with (test number only).
2. **A token that never expires.** The token on API Setup lasts 24 hours.
   - Business Settings → *Users → System users* → *Add* (for example "sarthi-api", role Admin).
   - *Add assets*: your **app** (full control) and your **WhatsApp account** (full control).
   - *Generate new token*: your app, expiry **Never**, permissions `whatsapp_business_messaging` and `whatsapp_business_management`. Copy it (shown once) → `WHATSAPP_ACCESS_TOKEN`.
3. **App secret:** App settings → Basic → *App secret → Show* → `WHATSAPP_APP_SECRET`. It proves an incoming webhook really comes from Meta.
4. **Webhook:** WhatsApp → *Configuration* → Webhook → *Edit*.
   - **Callback URL:** `https://<your-backend>/whatsapp/webhook` (the Render URL once deployed).
   - **Verify token:** any phrase you choose. Put the same phrase in `WHATSAPP_VERIFY_TOKEN` on the backend **before** clicking *Verify and save*.
   - Then *Webhook fields → Manage* → subscribe to **messages**.
5. **App mode:** switch the app to **Live** (top bar). It asks for a privacy policy URL and a category.

## 3. Environment variables

| Variable | What it is | Where it comes from |
|---|---|---|
| `WHATSAPP_ACCESS_TOKEN` | Permission to send | System-user token (step 2.2) |
| `WHATSAPP_PHONE_NUMBER_ID` | Which number sends (a long ID, not the phone number) | API Setup |
| `WHATSAPP_WABA_ID` | The WhatsApp Business Account; only needed to submit templates | API Setup |
| `WHATSAPP_APP_SECRET` | Checks incoming webhooks are from Meta | App settings → Basic |
| `WHATSAPP_VERIFY_TOKEN` | A phrase you choose, matched once when connecting the webhook | You make it up |
| `WHATSAPP_GRAPH_VERSION` | Meta API version (`v25.0` on dev) | Keep as is |
| `WHATSAPP_DISPLAY_NUMBER` | Shown to owners as "Bills are sent from" | The number, e.g. `+91 98…` |
| `WHATSAPP_JOURNEY_TEMPLATES` | `1` = send the journey as approved templates | Set after approval |
| `WHATSAPP_BILL_V3` | `1` = the bill as a picture (one line per item, discount, charges) and pickup/delivery wording for "accepted" (`sarthi_order_bill_*`, `sarthi_order_accepted_pickup/_delivery`). If the picture or a v3 template fails, the v2 message goes instead | Set after `python -m app.whatsapp_templates --submit` and Meta's approval |
| `WHATSAPP_PHARMACY_TOKEN` | The token a pharmacy's own number sends with (`store_channels.token_env` names it) | The same system-user token |
| `WHATSAPP_APP_ID` | Meta app ID, for uploading the sample bill when submitting image templates. Optional: asked from Meta when unset | Only for `--submit` |

All of them go on the **API service on Render**. Locally, only what you're testing is needed (`WHATSAPP_ACCESS_TOKEN` + `WHATSAPP_WABA_ID` to submit templates).

### Values for dev and prod (24 Dec 2026)

IDs are not secret, so they are written here. Secrets (`<…>`) are never put in this file: copy them from where the
next section says, straight into Render (or your local `.env`).

**Dev** (the develop API service on Render, and your local `.env`):

```bash
# Restaurants: Sarthi's shared number, account "Restaurant Agent"
WHATSAPP_PHONE_NUMBER_ID=1501245596404451        # +1 555-849-7312
WHATSAPP_WABA_ID=2893488351051548                # Restaurant Agent
WHATSAPP_DISPLAY_NUMBER=+1 555-849-7312
WHATSAPP_ACCESS_TOKEN=<system-user token>        # must manage Restaurant Agent AND Pharmacy Agent
WHATSAPP_GRAPH_VERSION=v25.0
WHATSAPP_JOURNEY_TEMPLATES=1                     # templates approved
WHATSAPP_BILL_V3=1                               # v3 picture bill approved (24 Dec)

# Pharmacy: Care Plus Medicals' own number, account "Pharmacy Agent" (store_channels.token_env)
WHATSAPP_PHARMACY_TOKEN=<same system-user token> # the row points at 1472650219271120, +1 555-302-2349

# Webhook (one app, one webhook for both accounts)
WHATSAPP_APP_SECRET=<app secret>
WHATSAPP_VERIFY_TOKEN=<the phrase typed in the webhook settings>

# The pharmacy bot's AI (either one working is enough; Sarvam is tried first)
SARVAM_API_KEY=<Sarvam key, with credits>
GROQ_API_KEY=<Groq key>

# Order alarms on owners' phones
WEB_PUSH_PUBLIC_KEY=<public key>
WEB_PUSH_PRIVATE_KEY=<private key>
WEB_PUSH_SUBJECT=mailto:<an address Sarthi reads>
```

**Prod** (the main API service on Render): the same, with these differences:

```bash
WHATSAPP_PHONE_NUMBER_ID=1567232076463285        # +91 83569 74862
WHATSAPP_WABA_ID=2893488351051548                # Restaurant Agent (same account, same templates)
WHATSAPP_DISPLAY_NUMBER=+91 83569 74862
WEB_PUSH_PUBLIC_KEY=<a pair of its own>          # generate a new pair for prod (below)
WEB_PUSH_PRIVATE_KEY=<a pair of its own>
```

No pharmacy on prod yet. When one goes live it gets a real number in the Pharmacy Agent account and its own
`store_channels` row. Prod's `store_channels` must never list 1567232076463285, or that row takes the restaurant
number's messages: check with `select phone_number_id, display_number from store_channels;`.

After changing them on Render, redeploy (Render restarts the service with the new values).

### Where each value comes from

| Variable | How to get it |
|---|---|
| `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_WABA_ID` | Already above. To check: developers.facebook.com → your app → WhatsApp → **API Setup**: each number shows its *Phone number ID*, under its *WhatsApp Business Account ID* |
| `WHATSAPP_ACCESS_TOKEN` | business.facebook.com → Settings → Users → **System users** → pick the Sarthi system user (or *Add* one, role Admin) → *Assign assets*: the app, **Restaurant Agent** and **Pharmacy Agent** (full control) → **Generate new token**: the app, expiry *Never*, permissions `whatsapp_business_messaging` + `whatsapp_business_management`. It is shown once: paste it straight into Render |
| `WHATSAPP_PHARMACY_TOKEN` | The same token as `WHATSAPP_ACCESS_TOKEN` (it manages both accounts). Locally: `WHATSAPP_PHARMACY_TOKEN=${WHATSAPP_ACCESS_TOKEN}` |
| `WHATSAPP_APP_SECRET` | developers.facebook.com → your app → App settings → **Basic** → App secret → *Show* |
| `WHATSAPP_VERIFY_TOKEN` | Any phrase you choose. developers.facebook.com → your app → WhatsApp → **Configuration** → Webhook → *Edit*: the same phrase goes in *Verify token* |
| `SARVAM_API_KEY` | dashboard.sarvam.ai → API keys. Top up credits under Billing ("No credits available" stops the pharmacy bot) |
| `GROQ_API_KEY` | console.groq.com → **API Keys** → *Create API key* (the old one has expired) |
| `WEB_PUSH_PUBLIC_KEY`, `WEB_PUSH_PRIVATE_KEY` | Generate a pair once per server: `.venv/bin/python -c "import base64;from py_vapid import Vapid01;from cryptography.hazmat.primitives import serialization as s;v=Vapid01();v.generate_keys();e=lambda b:base64.urlsafe_b64encode(b).rstrip(b'=').decode();print('WEB_PUSH_PUBLIC_KEY='+e(v.public_key.public_bytes(s.Encoding.X962,s.PublicFormat.UncompressedPoint)));print('WEB_PUSH_PRIVATE_KEY='+e(v.private_key.private_numbers().private_value.to_bytes(32,'big')))"`. Changing the pair later means every phone has to tap *Get alerts on this device* again |

### In Meta, once

- **Webhooks for both accounts:** developers.facebook.com → your app → WhatsApp → API Setup → step "Register your
  WhatsApp phone number" → **Subscribe webhooks** on for *Restaurant Agent* and for *Pharmacy Agent*.
- **Display names:** all three numbers must show *Approved* before they deliver anything. 7312 and 2349 are live
  numbers, not test numbers: they have no recipient list, and they don't appear on API Setup's "Try it out" (that
  shows only the app's free test number, 6465).
- **Templates:** Restaurant Agent has all of them; Pharmacy Agent has the six a pharmacy's own number sends
  (submitted 24 Dec, pending review). Check: `python -m app.whatsapp_templates --status` and
  `python -m app.whatsapp_templates --waba-id 1161961646760138 --status --only pharmacy`.

## 4. Templates

Submit (creates only the ones Meta doesn't have yet):

```bash
.venv/bin/python -m app.whatsapp_templates --submit
```

Check their status:

```bash
.venv/bin/python -m app.whatsapp_templates --status
```

| Template | When it's sent |
|---|---|
| `sarthi_order_receipt_v2` | Bill after the call: cash on delivery (UPI shown as an option) |
| `sarthi_order_receipt_prepaid_v2` | Bill after the call: pay first by UPI, reply DONE |
| `sarthi_order_accepted_v2` | The kitchen accepted (with its prep time) |
| `sarthi_order_ready_v2` | Ready for pickup (pickup orders only) |
| `sarthi_order_dispatched_v2` | On its way (rider name and number if the POS sends them) |
| `sarthi_order_delivered_v2` | Delivered: thanks, enjoy your meal |
| `sarthi_order_delivered_review_v2` | Delivered, for restaurants with a Google review link |
| `sarthi_order_cancelled_v2` | The kitchen cancelled, with the reason |
| `sarthi_restaurant_contact` | To a guest who asked for the restaurant team on a call: their reason and the number to contact |
| `sarthi_customer_request` | To the restaurant team's number (or the owner's): why that guest called, and their number |
| `sarthi_order_alert`, `sarthi_rx_order`, `sarthi_order_confirmation`, `sarthi_rx_request`, `sarthi_order_update`, `sarthi_rx_received` | Older ones, for stores chatting from their own number |

The journey templates end with the footer **"Powered by Sarthi AI"**, and carry no disclaimers. The v1 versions (without `_v2`) were deleted from Meta on 21 Dec 2026. A template's wording can't be edited after approval. To change it, edit `template_defs.py`, give it a new name in `app/whatsapp/notify.py` (or with the `WHATSAPP_TPL_*` variable), and submit again.

## 5. What each restaurant sets (owner dashboard)

- **AI agent → Phone, WhatsApp & payment**
  - *Order alerts go to*: the owner's WhatsApp number. It also sets up the phone line, so save it first.
  - *Restaurant team's number* (optional): given to guests who ask for the team on a call. Empty: the number above is given.
  - *UPI for payments*: the UPI ID and name on the account.
  - *How guests pay*: **Cash on delivery** or **Pay first by UPI** (needs a UPI ID).
- **Settings → Look and reviews:** *Google review link*, sent with the delivered message.
