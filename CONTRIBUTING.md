# Contribuindo / Contributing

Obrigado pelo interesse! / Thanks for your interest! PRs in Portuguese or English are welcome.

## Setup

```bash
git clone https://github.com/RegulusAnon/vidgrab.git && cd vidgrab
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
vidgrab doctor
pytest
```

The end-to-end tests need `ffmpeg` and spin up a local HTTP server — no internet access required. They are skipped automatically when ffmpeg is missing.

## Guidelines

- **Keep it simple.** No frontend build step: the UI is plain HTML/CSS/ES modules. No new runtime dependency without a good reason.
- **Site-specific extraction bugs belong to [yt-dlp](https://github.com/yt-dlp/yt-dlp/issues) or [gallery-dl](https://github.com/mikf/gallery-dl/issues)**, not here. VidGrab is the UI, queue and safety layer around them.
- **Bilingual:** every user-facing string goes in both `pt` and `en` — `src/vidgrab/web/static/i18n.js` (UI), `src/vidgrab/i18n.py` (API errors) and `TEXT` in `cli.py`.
- **New error type?** Add an `ErrorCode`, a classification rule in `errors.py`, translations in `i18n.py`, and a test case in `tests/test_units.py::test_classify`.
- **New well-known platform?** Add it to `_KNOWN` in `platforms.py` (name, brand color, domains, adult flag) and a test in `test_detect_known`.
- **Security:** never insert remote text with `innerHTML`; keep the CSP strict; validate every URL with `netguard.validate_url`.
- Run `ruff check src tests && ruff format src tests && pytest` before opening the PR.

## Project layout

See the [Architecture](README.md#architecture) section of the README.

## Conduct

Be kind and respectful. Do not post links to private, pirated or adult content in issues or PRs.
