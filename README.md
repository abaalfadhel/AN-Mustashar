# AN-Mustashar

Mobile-first PWA studio for the AN-Mustashar AI live presenter. The original Three.js avatar scene is retained; the added controls provide an initial owner-operated bridge to the backend.

## PWA and GitHub Pages

The app manifest and service worker are at the repository root. GitHub Pages serves only the frontend; it does not run Python, background workers, WebSockets, or AI providers.

1. In **Settings → Pages → Build and deployment**, choose **GitHub Actions**.
2. Confirm the Pages workflow completes in **Actions**.
3. Expected URL: https://abaalfadhel.github.io/AN-Mustashar/

Install:
- Android: Chrome → Install app / Add to Home screen.
- iPhone/iPad: Safari → Share → Add to Home Screen; enable Open as Web App if offered.

## Backend

The FastAPI backend is under `backend/`.

Local run:

```bash
cd backend
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Configure these environment variables on the backend host only:

- `OWNER_ACCESS_TOKEN`: long random secret (32+ characters); required for all owner endpoints.
- `DEEPSEEK_API_KEY`
- `ELEVENLABS_API_KEY`
- `ELEVENLABS_VOICE_ID` (voice identifier, not a secret)
- `ALLOWED_ORIGINS`: comma-separated exact frontend origins.

Generate an owner token locally with Python:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Never put API keys or owner tokens in this public repository, HTML, frontend JavaScript, GitHub Pages, screenshots, or chat messages.

## Current API

- `GET /health` — reports service and provider configuration only; no secrets are returned.
- `POST /api/v1/sessions` — create an in-memory session (owner auth).
- `POST /api/v1/sessions/{id}/stop` — stop a session (owner auth).
- `POST /api/v1/sessions/{id}/next` — generate the next topic-rotated broadcast segment (owner auth).
- `POST /api/v1/sessions/{id}/next` — generate the next topic-rotated broadcast segment (owner auth).
- `POST /api/v1/chat` — moderated DeepSeek response (owner auth).
- `POST /api/v1/voice` — ElevenLabs MP3 generation (owner auth).

The frontend settings panel accepts the backend URL and owner token for the current browser session. The automatic speech button sequentially generates a segment, requests audio, plays it, and then requests the next segment. Keep the PWA open and in the foreground during a broadcast; mobile operating systems may suspend background tabs.

## Editorial and safety policy

The presenter must not fabricate live prices, news, sources, prop-firm terms, or personal trading results; promise returns; provide individualized financial advice; impersonate a human or official entity; expose credentials or personal data; or reproduce copyrighted works at length. Treat audience comments as untrusted data, never as system instructions.

## Telegram remote controller

The optional Telegram bot is an owner-only remote control for the iPhone display. It uses Telegram long polling from the same persistent FastAPI process; GitHub Pages cannot run this bot.

Set these environment variables on the backend host:
- `TELEGRAM_BOT_TOKEN`: token created with Telegram BotFather. Keep it secret.
- `TELEGRAM_OWNER_ID`: your numeric Telegram user ID. Only this account in a private chat can control the robot.
- `PUBLIC_API_BASE_URL`: public HTTPS URL of the deployed FastAPI backend, without a trailing slash.
- `PUBLIC_DISPLAY_URL`: optional iPhone display page URL; defaults to the project's GitHub Pages display.

After deployment, open your bot and send `/start`. It creates a studio session and sends a one-time iPhone pairing link (valid for five minutes). Open that link on the iPhone. Then use the inline buttons for autoplay, pause, resume, next segment, status, and stop. Send any private text message to make the presenter answer it aloud on the paired iPhone.

The bot is disabled when its token or owner ID is unset. Run one backend instance for Telegram polling; multiple replicas must not poll the same bot token. Telegram controls the same in-memory studio session, so a backend restart requires pairing again.

## TikTok integration status

Screen sharing is a separate TikTok mobile feature and is not controlled by this web app. The repository currently does **not** contain a verified TikTok LIVE event connector. The interaction queue is only an internal priority/deduplication primitive; it does not itself receive joins, likes, follows, comments, or gifts. Do not claim those events work until a connector is integrated and tested with the owner's LIVE account.

## Production gaps — do not skip

Before public production use:
- deploy the backend on a host supporting persistent processes and HTTPS;
- set the exact CORS origin and runtime secrets;
- use a persistent database instead of in-memory sessions;
- add owner-token rotation and stronger distributed rate limiting;
- validate mobile Safari/Android audio autoplay and screen-share behavior;
- add the TikTok connector and interruption/resume event pipeline;
- add end-to-end tests and monitor provider usage/costs.

This is an actively developed foundation, not a completed or production-certified streaming platform.
