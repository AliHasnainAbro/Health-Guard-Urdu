---
title: HealthGuard Urdu
emoji: 🩺
colorFrom: blue
colorTo: green
sdk: static
---

# HealthGuard Urdu frontend

This is a responsive, single-page claim checker for the HealthGuard Urdu API.
It supports Urdu/Roman Urdu direction controls, sample claims, character counting,
loading and error states, result summary and evidence tabs, source links,
counter-message copy/share/script conversion, and expandable usage guidance.
Audio is shown when the API can generate it.

Before deploying, set `BACKEND_URL` in `index.html` to the public API URL.
Then set the backend's `FRONTEND_ORIGINS` environment variable to the exact
origin of this static site (for example, your Hugging Face Space URL) so the
browser can call the API.

The page calls `POST /check-claim` with `Accept: application/json`. The API
continues to return its HTML result for ordinary browser form submissions.
Never put backend API keys in this static frontend.
