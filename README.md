# BTST Sniper

A lightweight, rule-based scanner for NSE F&O BTST opportunities. It verifies Groww access, then downloads the current NSE F&O underlying-symbol universe for the next scanning step.

## Setup

1. Install Python 3.9 or later and [uv](https://docs.astral.sh/uv/).
2. Clone this repository, then run `uv sync`.
3. Copy `.env.example` to `.env`.
4. Create a Groww Trading API key and secret, then place them in `.env`.
5. Run `uv run python main.py`.

Groww API-key approval is required each trading day. This project uses the API key and secret flow; no credentials are stored in source code.

## Configuration

All credentials live in `.env`:

```env
GROWW_API_KEY=your_api_key
GROWW_API_SECRET=your_api_secret
```

`.env` is ignored by Git. Do not commit it.

## Example output

```text
Groww connection successful. NSE F&O access is enabled.
Active segments: CASH, FNO
NSE F&O underlyings downloaded: 225
```

## Error handling

The connection test retries temporary API failures three times. It prints an actionable message for missing credentials, an unapproved/invalid API key, network failures, missing F&O access, a missing SDK, or a failed/empty instrument download. It does not print stack traces during normal use.

## Tests

Run `uv run python -m unittest`.
