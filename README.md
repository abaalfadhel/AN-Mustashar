# AN-Mustashar

AN-Mustashar is a mobile-first AI live-presenter studio. The repository contains the Three.js avatar scene, the initial PWA shell, and an early FastAPI backend foundation.

## PWA

- Web app manifest: `manifest.webmanifest`
- Service worker: `sw.js`
- App icon: `icon.svg`
- Display mode: standalone
- Layout target: portrait 9:16
- GitHub Pages workflow: `.github/workflows/deploy-pages.yml`

### Enable GitHub Pages

Open **Settings → Pages → Build and deployment**, select **GitHub Actions**, then verify the workflow in **Actions**.

Expected project URL: `https://abaalfadhel.github.io/AN-Mustashar/`

### Install

- Android: open the HTTPS URL in Chrome and choose **Install app** or **Add to Home screen**.
- iPhone/iPad: open the HTTPS URL in Safari, choose **Share → Add to Home Screen**, and enable **Open as Web App** if shown.

## Backend foundation

The initial API lives in `backend/app`.

Run locally:

```bash
cd backend
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Available initial endpoints:

- `GET /health` — service and provider-configuration status (never returns credentials).
- `POST /api/v1/sessions` — create an in-memory presenter session.
- `POST /api/v1/sessions/{session_id}/stop` — stop a session.
- `POST /api/v1/chat` — call the configured DeepSeek model with editorial/safety policy.
- `POST /api/v1/voice` — generate MP3 audio using the configured ElevenLabs voice.

The live-event queue in `backend/app/interactions.py` is only a normalized event-processing primitive. It is **not** a TikTok connector. Real join/like/follow/comment/gift events require a separately verified integration and must not be represented as working until tested against the user's LIVE account.

## Secrets and deployment safety

This repository is public. Never commit `.env`, API keys, access tokens, TikTok stream keys, passwords, private user data, generated audio, or session logs.

Set provider credentials only as runtime environment secrets on the backend host:

- `DEEPSEEK_API_KEY`
- `ELEVENLABS_API_KEY`
- `ELEVENLABS_VOICE_ID` (the selected voice ID is a non-secret setting)

Do not put provider keys in GitHub Pages, frontend JavaScript, HTML, or GitHub Actions artifacts. GitHub Pages serves static files; it does not run the FastAPI backend or persistent workers.

**Before public production deployment:** add owner authentication, request rate limits, persistent session storage, HTTPS backend configuration, and an allow-listed production origin. The current API foundation is not yet safe to expose as an unrestricted public endpoint.

## Current status

Implemented in the repository: PWA shell, static Pages workflow, FastAPI scaffold, DeepSeek request adapter, ElevenLabs TTS adapter, initial editorial policy, and event-priority/deduplication primitives.

Not yet implemented or verified: owner login, production rate limiting, persistent database, TikTok LIVE event connector, browser audio queue and interruption/resume wiring, one-button broadcast orchestration, and end-to-end Android/iOS tests.
