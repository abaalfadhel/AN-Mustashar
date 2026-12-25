# AN-Mustashar

AN-Mustashar is a mobile-first AI live-presenter studio. The current repository contains the Three.js avatar scene and the first Progressive Web App (PWA) shell.

## PWA

- Web app manifest: `manifest.webmanifest`
- Service worker: `sw.js`
- App icon: `icon.svg`
- Display mode: standalone
- Layout target: portrait 9:16
- GitHub Pages deployment workflow: `.github/workflows/deploy-pages.yml`

### Enable GitHub Pages

1. Open **Settings → Pages** in this repository.
2. Under **Build and deployment → Source**, choose **GitHub Actions**.
3. Open **Actions** and allow the first deployment to complete.
4. The expected project URL is `https://abaalfadhel.github.io/AN-Mustashar/`.

### Install on Android

Open the deployed HTTPS URL in Chrome, use the browser menu, then choose **Install app** or **Add to Home screen**.

### Install on iPhone and iPad

Open the deployed HTTPS URL in Safari, tap **Share**, choose **Add to Home Screen**, then enable **Open as Web App** if that option appears.

## Security boundary

This repository is public. Never commit API keys, access tokens, TikTok stream keys, passwords, private user data, or production environment files. DeepSeek and ElevenLabs credentials must be stored only as runtime secrets on the backend host. GitHub Pages hosts static frontend files only; it does not run the Python API or persistent background workers.

## Current implementation status

The PWA shell and static GitHub Pages deployment workflow are prepared. The AI backend, secure API proxy, live comment integration, audio queue/interruption engine, and automated TikTok workflow are separate implementation tasks and are not claimed to be operational yet.
