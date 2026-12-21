# WhatsApp setup (Sarthi's number)

Sarthi's own WhatsApp number is the go-between for every restaurant that takes phone orders through Sarthi:

- **After a call** it sends the guest the bill as *Team Sarthi*, on the restaurant's behalf.
- **While the order is in progress** it sends each step the kitchen reports through the POS: accepted, ready for pickup, on its way, delivered (with a Google review link), cancelled.
- **Pay-first restaurants:** the bill carries the UPI ID and asks the guest to reply **DONE**. Sarthi thanks them and asks the owner to check the payment and accept.
- **Any other message** to the number gets the concierge: a tap-to-choose list of restaurants, and the number to call.

Code: `app/phone/journey.py` (journey messages), `app/whatsapp/concierge.py` (messages to Sarthi's number), `app/whatsapp/template_defs.py` (template wording), `app/whatsapp_templates.py` (submits templates to Meta).

---

## Pending (do these before WhatsApp goes fully live)

- [ ] **Add `WHATSAPP_WABA_ID`** to `.env` (and Render), then submit the templates: `python -m app.whatsapp_templates --submit`.
- [ ] **Templates approved** in WhatsApp Manager → Message templates (check with `python -m app.whatsapp_templates --status`).
- [ ] **Switch templates on:** set `WHATSAPP_JOURNEY_TEMPLATES=1` on Render once the journey templates are approved. Until then journey messages go as plain text, which only reaches guests who messaged in the last 24 hours.
- [ ] **Webhook** pointed at Render (`https://<render-url>/whatsapp/webhook`) and subscribed to `messages`, so DONE replies and the concierge work.
- [ ] **Permanent token:** a system-user token (never expires) in `WHATSAPP_ACCESS_TOKEN`, replacing the 24-hour token from API Setup.
- [ ] **Care Plus Medicals** sends from its own number (+1 555 617 6465), using the token in `WHATSAPP_ACCESS_TOKEN` (`store_channels.token_env`). If `WHATSAPP_ACCESS_TOKEN` changes to a token from a different WhatsApp Business Account, give Care Plus its own variable first (for example `WHATSAPP_TOKEN_CAREPLUS`) and update its `token_env`. Otherwise its messages stop.
- [ ] **Production number:** replace the +1 555 test number (it reaches only up to 5 registered recipients) with a real Indian business number, display name "Sarthi", after business verification.
- [ ] **Payment method** added in WhatsApp Manager (template messages are charged per message).
- [ ] **App mode Live** in the developer portal (needs a privacy policy URL).
- [ ] **Check the review template's category.** Meta may file `sarthi_order_delivered_review_v2` under Marketing (it asks for a review). It still works but costs more; if needed, the review ask can become a separate message.

---

## 1. Meta Business Suite (business.facebook.com)

1. **Business verification:** Settings → Business info → *Start verification*. Upload GST or PAN. Needed for a real number's display name and higher sending limits.
2. **Payment method:** WhatsApp Manager → *Payment settings* → add a card.
3. **Phone number (production):** WhatsApp Manager → *Phone numbers* → *Add phone number*. Use a number that isn't on the WhatsApp app. Set the display name ("Sarthi") and verify by SMS or call.
   The **+1 555** number Meta gives you is a test number: it can only message the up-to-5 numbers you add under API Setup → "To".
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
| `WHATSAPP_GRAPH_VERSION` | Meta API version (default `v23.0`) | Keep as is |
| `WHATSAPP_DISPLAY_NUMBER` | Shown to owners as "Bills are sent from" | The number, e.g. `+91 98…` |
| `WHATSAPP_JOURNEY_TEMPLATES` | `1` = send the journey as approved templates | Set after approval |
| `WHATSAPP_BILL_V3` | `1` = the bill as a picture (one line per item, discount, charges) and pickup/delivery wording for "accepted" (`sarthi_order_bill_*`, `sarthi_order_accepted_pickup/_delivery`). If the picture or a v3 template fails, the v2 message goes instead | Set after `python -m app.whatsapp_templates --submit` and Meta's approval |
| `WHATSAPP_APP_ID` | Meta app ID, for uploading the sample bill when submitting image templates. Optional: asked from Meta when unset | Only for `--submit` |

All of them go on the **API service on Render**. Locally, only what you're testing is needed (`WHATSAPP_ACCESS_TOKEN` + `WHATSAPP_WABA_ID` to submit templates).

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
