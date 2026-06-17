# Salesforce Case Triage Assistant

A browser-automation tool that takes a Salesforce support case, pulls every relevant field (description, asset/product info, priority, customer impact, etc.), and hands it off to an LLM-backed Slackbot to generate a structured triage report — problem statement, suggested internal-knowledge-base searches, relevant CLI commands, an escalation checklist, and a draft customer email.

It was built to solve a real workflow problem in a technical-support role: turning the first 10–15 minutes of "read the case, figure out what's going on, decide what to search for, draft a response" into a single automated step.

## Why this exists

Support engineers spend a lot of time on repetitive case intake: opening a case, reading through often-messy free-text fields, cross-referencing product version and environment details, and starting the same handful of searches every time. This script automates the *extraction* step (which is mechanical and error-prone when done by hand across dozens of cases a day) and uses an LLM prompt template to generate a consistent, structured starting point for the *analysis* step — without ever fabricating findings; the prompt explicitly instructs the model to flag when a search hasn't actually been performed rather than guess.

## How it works

1. Connects to an already-running Chrome instance over the Chrome DevTools Protocol (so you stay logged into Salesforce/Slack — no credential handling in the script).
2. Navigates to a configurable Salesforce list view and opens the case number you enter.
3. Extracts case fields using a multi-strategy fallback cascade, because Salesforce Lightning renders the same field differently depending on layout, permissions, and component type:
   - Targeted DOM search for Lightning Web Component containers
   - Direct `.value` read for textarea-backed fields (React-controlled inputs)
   - Rich-text output field extraction
   - Full-page text extraction with label-based slicing, as a last-resort fallback
4. Merges the results from all strategies and keeps whichever extraction came back most complete.
5. Builds a detailed triage prompt from the extracted fields and pastes it into a Slack bot (optionally auto-sending it).

## What this demonstrates

- **Robust web scraping under uncertainty** — rather than relying on one selector, the extraction logic tries four independent strategies and merges results, which is what real-world scraping against a frequently-changing enterprise UI (Salesforce Lightning) actually requires.
- **Prompt engineering for reliability** — the generated prompt has explicit anti-hallucination instructions (never fabricate a knowledge base reference, explicitly state when a search wasn't performed) rather than just asking the model to "analyze the case."
- **Pragmatic automation design** — uses an existing logged-in browser session via CDP instead of handling credentials, and is fully configurable via environment variables rather than hardcoded values.
- **Modular structure over a script dump** — navigation, extraction, prompt-building, and Slack delivery are separate modules with a single orchestration entry point, so each concern can be read, tested, or swapped independently (e.g. retargeting this at a different ticketing system only touches `salesforce_navigation.py` and `case_extraction.py`).

## Project structure

```
salesforce-case-triage-assistant/
├── triage_assistant/
│   ├── __init__.py
│   ├── __main__.py          entry point: python -m triage_assistant
│   ├── main.py               orchestrates the end-to-end workflow
│   ├── config.py             environment-driven settings and field labels
│   ├── browser.py            generic Chrome/CDP helpers
│   ├── salesforce_navigation.py   opening the case list, finding a case
│   ├── case_extraction.py    multi-strategy field/description extraction
│   ├── prompt_builder.py     builds the AI triage prompt from extracted fields
│   └── slack_integration.py  Slack sign-in, composer, snippet automation
├── requirements.txt
├── .env.example
└── README.md
```

The original version of this project was a single ~3,500-line script. It's
split here along the natural seams of the workflow — getting to the right
page (`salesforce_navigation`), pulling data out of it (`case_extraction`),
turning that data into a prompt (`prompt_builder`), and handing it to Slack
(`slack_integration`) — so each piece can be read, tested, or replaced on
its own. `config.py` centralizes every value that varies by org so nothing
else in the codebase needs to change to point this at a different
Salesforce instance or Slack workspace.

## Setup

```bash
pip install -r requirements.txt
```

1. Launch Chrome with remote debugging enabled:
   ```bash
   chrome.exe --remote-debugging-port=9222
   ```
2. Log into Salesforce and Slack in that Chrome window (one time).
3. Copy `.env.example` to `.env` and fill in your org's Salesforce list-view URL and Slack workspace details (see comments in the file), then load it (e.g. `export $(cat .env | xargs)` on macOS/Linux, or use a tool like `python-dotenv` if you prefer).
4. Run it:
   ```bash
   python -m triage_assistant
   ```
5. Enter a case number when prompted. The script opens the case, extracts the details, prints a summary, and pastes the generated prompt into Slack.

By default the script pastes the prompt into Slack but does **not** send it (`SEND_TO_SLACKBOT = False`), so you can review before sending.

## Notes on the included prompt template

The bundled prompt template is written for a generic enterprise storage-infrastructure support context as a concrete example of domain-specific prompt design — adapting it to a different product area mainly means rewriting `triage_assistant/prompt_builder.py` for your own domain's terminology, common failure modes, and internal routing conventions. The case-extraction logic in `case_extraction.py` is product-agnostic and needs no changes.

## Disclaimer

This is a personal portfolio project demonstrating browser automation and LLM prompt design. All organization-specific values (Salesforce instance URLs, Slack workspace IDs, SSO domains) have been replaced with placeholders and must be supplied via environment variables — see `.env.example`. This project does not include, reference, or rely on any non-public source code, credentials, or confidential data from any employer.

## License

MIT — see [LICENSE](LICENSE).
