# Running Sarthi locally

Copy-paste steps to run the app on your laptop. Each block is one terminal tab.

Project folder: `/Users/mintoak/Desktop/restaurant-voice-agent`

---

## Every time

### Tab 1: Backend API (FastAPI, port 8000)

```bash
cd /Users/mintoak/Desktop/restaurant-voice-agent
source .venv/bin/activate
uvicorn app.main:app --reload --port 8000
```

Check it: open http://localhost:8000/health (should start with `{"status":"ok"`). API docs: http://localhost:8000/docs

### Tab 2: Web app (Next.js, port 3000)

Next.js 16 needs Node 20 or newer; your default Node is 18, so switch first.

```bash
cd /Users/mintoak/Desktop/restaurant-voice-agent/web
nvm use 22
npm run dev
```

Open http://localhost:3000

| Page | URL |
|---|---|
| Home | http://localhost:3000 |
| Samvaad browser test call (tool log, timer, cost) | http://localhost:3000/sarvam |
| Owner console | http://localhost:3000/owner |
| Staff admin | http://localhost:3000/admin |
| A restaurant's ordering page | http://localhost:3000/r/borivali-biryani-centre |

That's all you need for the web app and the `/sarvam` test page.

---

## Only when you need it

### Tab 3: Samvaad tools against your local backend (ngrok)

Samvaad's tools normally point at the live Render server, so you don't need this for normal testing. Use it only to
test **local, unpushed backend code** with the Samvaad agent.

```bash
ngrok http 8000
```

Copy the `https://….ngrok-free.app` address it prints, and in Samvaad replace the Render URL with it in every tool's
URL. The ngrok inspector (every request and reply) is at http://localhost:4040. **Switch the tools back to the
Render URL when you're done**, or real calls will fail once your laptop is off.

### Tab 4: LiveKit realtime voice worker (the phone icon in the web chat)

Needs the LiveKit packages, which are not installed in `.venv` yet. One-time install:

```bash
cd /Users/mintoak/Desktop/restaurant-voice-agent
source .venv/bin/activate
pip install -r requirements-livekit.txt
```

Then, each time:

```bash
cd /Users/mintoak/Desktop/restaurant-voice-agent
source .venv/bin/activate
python -m app.voice.livekit_worker dev
```

Push-to-talk in the web chat works without this worker.

---

## Run the tests

```bash
cd /Users/mintoak/Desktop/restaurant-voice-agent
source .venv/bin/activate
python -m pytest -q
```

7 tests in `test_call_speech.py` and `test_worker_stores.py` fail until the LiveKit packages above are installed.

Type-check the web app:

```bash
cd /Users/mintoak/Desktop/restaurant-voice-agent/web
nvm use 22
npx tsc --noEmit -p .
```

---

## First-time setup (or after pulling new dependencies)

Run these if `uvicorn` or `npm run dev` complains about a missing module, or after a pull that changed
`requirements.txt` or `web/package.json`.

```bash
cd /Users/mintoak/Desktop/restaurant-voice-agent
source .venv/bin/activate
pip install -r requirements.txt
```

```bash
cd /Users/mintoak/Desktop/restaurant-voice-agent/web
nvm use 22
npm install
```

Secrets live in `.env` (backend) and `web/.env.local` (web; `BACKEND_URL=http://localhost:8000`). Both already
exist on this laptop. On a new machine, copy `.env.example` and `web/.env.example` and fill them in.

---

## Terminal-only (no browser)

```bash
cd /Users/mintoak/Desktop/restaurant-voice-agent
source .venv/bin/activate
python cli.py                 # text chat with Kabir (restaurant)
python voice_cli.py           # push-to-talk voice with your mic and speakers
```

Add `quick_commerce` after either command for Veer (kirana).

---

## Troubleshooting

**`Address already in use`** (an old server is still running):

```bash
kill -9 $(lsof -ti :8000) 2>/dev/null
```

```bash
kill -9 $(lsof -ti :3000) 2>/dev/null
```

**`npm run dev` fails with a Node version error:** you're on Node 18. Run `nvm use 22` in that tab, then try again.

**Web app loads but shows no data / API errors:** Tab 1 isn't running, or crashed. Look at Tab 1 for the error.

**Quick backend check:**

```bash
curl -s http://localhost:8000/health
```
