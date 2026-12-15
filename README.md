# TaskLink

Describe a browser task in plain English, get a shareable link, and whoever opens it watches an AI agent do the task in a live browser. When the task needs a password, a verification code or a payment, the agent stops and hands the browser to the person, then carries on when they hand back.

> Your mom asks how to turn on dark mode in LinkedIn. Instead of explaining it over a call, you send her a link. She opens it, presses **Run**, and watches it happen, signing in herself when asked.

## How it works

```
 Creator                         TaskLink server                          Person with the link
 ───────                         ───────────────                          ────────────────────
 "Turn on dark mode in    ──►  POST /api/tasks  → link /t/{slug}
  LinkedIn settings"
                                                                    ◄──  opens link, presses Run
                               POST /api/tasks/{slug}/runs
                               ├─ launches Chrome (own DevTools port)
                               ├─ Browser Use agent + Claude drives it
                               └─ LiveView: CDP screencast ───── WS ──►  live picture + step log
                                                                          "Agent is driving"
 password / OTP / payment ──►  agent calls request_human_help ── WS ──►  "Your turn"
                               (agent paused)                     ◄──    clicks + typing go into
                                                                         the remote page over CDP
                               POST /api/runs/{id}/resume         ◄──    "Hand back to agent"
                               agent continues → summary          ──►    "Done"
                               successful steps saved as a recipe → next run replays them
```

- **Agent:** [Browser Use](https://github.com/browser-use/browser-use) 1.0 with Claude via the Anthropic API. The agent writes small Python steps against Chrome DevTools Protocol (CDP).
- **Live view:** TaskLink launches Chrome itself and keeps a second CDP connection beside the agent's. It follows whichever tab the agent works in, streams it with `Page.startScreencast`, and during a hand-off replays the person's mouse and keyboard with `Input.*`.
- **Hand-off (human in the loop):**
  - The agent is never given passwords, codes or card numbers. It's told to call `request_human_help` for sign-ins, codes, payments, CAPTCHAs and any final irreversible click.
  - A page check spots visible password, one-time-code and card fields and flags them in the step log.
  - The person can only control the browser while the agent is paused.
- **Step log:** the agent is told to start every step with a plain-English comment ("Opening LinkedIn settings"). That line is what the person sees.
- **Replay cache ("Saved recipe"):** after a successful run, the agent's steps are saved on the task. The next run gets them as a known-working plan, so it takes fewer model calls and runs faster. If the site changed, the agent adapts.
- **Cost controls:** a step limit per run (`TASKLINK_MAX_STEPS`), at most 2 runs at once, and Browser Use's extra "judge" model call is turned off. Each finished run shows its Claude cost.

## Tech stack

| Layer | Tools |
|---|---|
| Backend | Python 3.12+, FastAPI, Uvicorn, WebSockets, SQLModel + SQLite, pydantic-settings |
| Agent | Browser Use 1.0.12 (pinned), Claude via Anthropic API, Chrome/Chromium over CDP |
| Frontend | React 19, Vite, TypeScript, Tailwind CSS 4, shadcn/ui components, React Router, Sonner |
| Tooling | uv, Ruff, pytest, Logfire (optional tracing), Docker |

## Run it locally

You need Python 3.12+, [uv](https://docs.astral.sh/uv/), Node 20+, and Google Chrome (or Chromium/Edge).

1. **Add your API key.** Copy `.env.example` to `.env` (one already exists if you followed the setup), then set:
   ```
   ANTHROPIC_API_KEY=your-key-here
   ```
   Create a key in the Claude Console under **Keys**. Keep `TASKLINK_MODEL=claude-haiku-5-5` while testing; it's the cheapest. Switch to `claude-sonnet-5-5` for demos.

2. **Install and build:**
   ```bash
   uv sync
   ```
   ```bash
   cd frontend && npm install && npm run build && cd ..
   ```

3. **Start the server:**
   ```bash
   uv run python -m app.serve          # add --reload while developing
   ```
   Open http://127.0.0.1:8000. TaskLink also listens on port 8001, which is only for a tunnel (see below).

**Frontend development with hot reload:** keep the server running and, in another terminal, run `cd frontend && npm run dev`, then open http://localhost:5173 (API calls are proxied to port 8000).

## Settings (`.env`)

| Variable | Default | Meaning |
|---|---|---|
| `ANTHROPIC_API_KEY` | (empty) | Required to run tasks |
| `TASKLINK_MODEL` | `claude-haiku-5-5` | Model the agent uses |
| `TASKLINK_MAX_STEPS` | `25` | Most model steps per run |
| `TASKLINK_BROWSER` | `chromium` | `chromium`: any installed Chromium-family browser with a fresh profile. `chrome`: Google Chrome with a fresh profile. `chrome-profile`: Chrome with a saved TaskLink profile in `data/chrome-profile`, so logins persist between runs. Use **Open sign-in window** on the home page to sign in once; runs take turns on this profile and can't start while that window is open. Anyone who opens your links runs them signed in as you |
| `TASKLINK_HEADLESS` | `true` | Set `false` to also see the Chrome window on your screen |
| `TASKLINK_BASE_URL` | `http://localhost:8000` | Public address used in share links from the API |
| `TASKLINK_PUBLIC_PORT` | `8001` | The only port a tunnel may forward to. Everyone arriving here can open and run the task their link is for, and nothing else: no list of links, no creating links, no saved sign-ins, and runs always use a fresh browser |
| `TASKLINK_PUBLIC_URL` | empty | The address clients use, if you have a fixed one. Empty: TaskLink asks a running ngrok (`scripts/share.sh`), then a cloudflared quick tunnel, for the address of the tunnel on the public port |
| `LOGFIRE_TOKEN` | (empty) | Turns on Logfire tracing of requests and every Claude call |
| `TASKLINK_CHROME_NO_SANDBOX` | `false` | Needed inside most containers |

## Tests and linting

```bash
uv run pytest
```
```bash
uv run ruff check app tests
```

## Docker

```bash
docker build -t tasklink .
```
```bash
docker run -p 8000:8000 --env-file .env -v tasklink-data:/app/data tasklink
```

## Limits worth knowing

- **The browser runs on the server, not on the viewer's computer.** It isn't signed into their accounts, so they sign in during a hand-off. Running inside the viewer's own Chrome would need a browser extension.
- **Links only work where the server is reachable.** Locally that's your machine; deploy it to share links with other people.
- **Anyone with a link can run its task.** There are no accounts yet, so only share links with people you trust, and each run uses your API credits.
- **The agent works from screenshots and page content.** Password fields show as dots, but other things the person types during a hand-off (such as a one-time code) can appear in the screenshots the agent sees afterwards.

## Project layout

```
app/
  main.py          FastAPI routes, WebSocket, serves the built frontend
  config.py        settings from .env
  db.py            Task, Run, Step tables (SQLite)
  agent/
    chrome.py      launches Chrome with a DevTools port
    cdp.py         CDP client + LiveView (screencast, input, sensitive-field check)
    runner.py      runs Browser Use + Claude, hand-off pause, step log, replay cache
frontend/src/
  pages/Home.tsx       create links, list and search them
  pages/TaskPage.tsx   the shared link: live view, hand-off, result
  components/LiveView.tsx  control strip + live browser + remote input
tests/             API and runner tests
```
