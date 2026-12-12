# QA walkthrough: Arjun phone ordering, The Fusion Kitchen Sandbox

Arjun is our AI voice agent. A guest calls and orders in Hindi, English or Hinglish. Arjun reads the order back, and after
the guest says "haan" the order goes to Petpooja as a KOT. The guest gets the bill and status updates on WhatsApp, and
the owner sees every call and order on the owner console. All testing is on the **sandbox**, so no real kitchen gets
your orders.

Scenarios and results: [QA Test Cases sheet](https://docs.google.com/spreadsheets/d/1TsHPsl0ORtEGg1-1GaTwKObIlA0jxy0NJqv9Xf0cWrU/edit), tab **QA scenarios**.

## 1. Links and logins

| What | Link / value |
|---|---|
| **Browser call page** | https://restaurant-voice-agent-iota.vercel.app/sarvam?store=the-fusion-kitchen-sandbox |
| **Owner login** | https://restaurant-voice-agent-iota.vercel.app/owner |
| **Owner console (sandbox)** | https://restaurant-voice-agent-iota.vercel.app/owner/9d77ab8e-8c26-41f5-a2af-99f942afdb72 |
| Menu | Owner console → **Menu** tab |
| **Phone number to call Arjun** | ________ |
| Petpooja sandbox panel | ________ (outlet "The Fusion Kitchen [51217]") |
| WhatsApp business number | ________ |
| Bug tracker | ________ |

| Login | Username / email | Password |
|---|---|---|
| Owner console | ________ | ________ |
| Petpooja sandbox | ________ | ________ |

## 2. Before you start

- Use Chrome on a laptop, with a headset (speakers cause echo).
- Send Rutvij your WhatsApp number to be added to the test list. Then send "hi" to the WhatsApp business number, and
  again if 24 hours pass without messaging it.
- Log in to the owner console and the Petpooja panel.

## 3. Make a test call (browser)

1. Open the **browser call page** link above. Always use the link: don't pick a restaurant from the buttons.
2. Pick Hindi or English, press **Start call**, and allow the microphone.
3. Note the **Samvaad agent version** shown under the timer.
4. Arjun greets: "नमस्ते, मैं अर्जुन बोल रहा हूँ, आज आप क्या ऑर्डर करेंगे?"
5. Order, e.g. "Ek Paneer Tikka Pizza aur do Butter Naan". The **Live order** and **Tools called** panels show what the
   system really did.
6. Choose pickup or delivery, give your name and WhatsApp number.
7. Arjun reads the order back once with the total. Say "haan", then note the **6-letter order code**.

**From a phone:** call the number above. The same flow, except Arjun offers to send the bill to the number you're
calling from, "Mera order kahan hai?" works, and there are no panels (check the owner console instead).

## 4. What to check after every call

- The cart is exactly what you asked for: dish, quantity, size, notes.
- One read-back, and no order without your "haan".
- Every total Arjun said matches the owner console, Petpooja and the WhatsApp bill.
- KOT in Petpooja, bill on your WhatsApp, and the call with its transcript in the owner console's **Call log**.
- When you move the order in Petpooja (Accept, Food ready, Dispatch, Delivered, Reject), the guest gets a WhatsApp
  for each step. Pickup orders get "ready for pickup", never "on its way". Every message says "The Fusion Kitchen".

## 5. Running scenarios and logging bugs

- Put your name in **Tester**, follow **How to run**, and judge by **Pass when**. Fill in the result, date and order code.
- Run S01–S04 first: if they fail, stop and tell Rutvij. Phone-only scenarios are P01–P08.
- For a bug, log the order code, browser or phone, the Samvaad version, what you said, what Arjun did, and what you
  expected. Put the bug ID in the sheet.
- P0 must pass before go-live.

## 6. Known issues (don't log again)

- The call can switch to English after an English address.
- Arjun sometimes suggests more than one add-on.
- Alcohol on the sandbox menu can be ordered (decision pending).

**Not bugs:** the greeting has no restaurant name, the WhatsApp bill is always in English, and Arjun rounds totals when
speaking.
