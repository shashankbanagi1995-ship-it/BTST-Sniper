# Ad-hoc Debug/Exploration Scripts

These are one-off scripts used during development to probe the live Groww API (discovering correct symbol formats, option-chain signatures, candle-interval values, etc.). They are **not part of the production pipeline** (`main.py` never imports anything from here) and are **not run by the test suite**.

Run them from the project root, e.g.:

```
python scripts/simple_api_test.py
```

They require valid Groww credentials in `.env` at the project root and will make live API calls.

**Never hardcode real credentials into any of these scripts** — one of them (`setup_integration_tests.bat`) was found with a real access token pasted directly into a prompt string and had to be sanitized (see `CHANGELOG.md`). Use `.env` only.
