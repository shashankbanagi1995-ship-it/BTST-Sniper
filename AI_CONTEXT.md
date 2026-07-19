# AI Context — BTST Sniper

> **Read this file first.** It is the entry point for any AI assistant (Claude Code, ChatGPT/Codex, GitHub Copilot, Gemini, or any other model-driven agent) working on this repository. It is designed to be read in under two minutes and to prevent an agent from re-deriving context that already exists here.
>
> For deeper detail, follow the cross-references at the end of each section rather than re-reading the whole codebase.

---

## 1. What this project is (60-second version)

**BTST Sniper** is a rule-based, semi-automated scanner that implements a BTST ("Buy Today, Sell Tomorrow") options-trading strategy on NSE F&O stocks, using the Groww broker API as the sole data/broker source.

It is **not** a fully automated trading bot. It is a decision-support pipeline: it connects to Groww, downloads the tradeable universe, screens it against a fixed set of technical rules at specific times of the trading day, and prints a shortlist of qualified CALL/PUT candidates for a human to act on. There is a deliberate manual checkpoint (news verification) built into the workflow — this is by design, not a missing feature.

The codebase has evolved through several phases, each documented under its own name in the code and comments. **Phase 3 (Spot Qualification Engine) is the current live entry point** (`main.py`). An earlier approach (Phase 2, a daily 6-rule scanner) still exists in `scanner.py` but is no longer called from `main.py`. A later stage (Phase 4, Option Confirmation Engine) is implemented as standalone, tested modules but is **not yet wired into `main.py`**.

For the full technical breakdown of what exists today, see [ARCHITECTURE.md](ARCHITECTURE.md) and [PROJECT_STATUS.md](PROJECT_STATUS.md).

## 2. Project objective

Implement, in software, a specific rule-based BTST options strategy (referred to throughout the codebase as Dr. Gokul Chhabra's BTST Sniper strategy) so that a trader can, at fixed points in the trading day, get a small, high-confidence list of stocks whose spot price action and options liquidity/trend indicators justify a same-day BTST options entry.

The system must:
- Apply the strategy's rules **exactly as specified**, not approximate them.
- Never silently fail — every rejection must have a stated reason.
- Never place trades or manage risk on its own; it stops at "confirmed candidate."

The full rule set (as currently reconstructed from the implementation) lives in [PRD.md](PRD.md).

## 3. Design principles

1. **The strategy is the specification.** Code changes exist to implement the strategy correctly, not to "improve" it with the author's own trading ideas. See §5.
2. **Fail loud, not silent, for code-level errors; fail quiet, with a reason, for strategy-level rejections.** A malformed API response or a wrong parameter should surface clearly (this project has already shipped bugs where broad `except Exception` blocks masked a real API-contract error as "no data" — see [PROJECT_STATUS.md](PROJECT_STATUS.md) for the incident). A stock that legitimately fails an RSI/wick/breakout rule should be skipped quietly with a one-line reason, because that is expected, routine behavior.
3. **One symbol's failure never stops the scan.** Every per-symbol fetch is defensive and returns `None`/skips on error; this pattern must be preserved in any new code.
4. **No credentials in source.** Groww API key/secret/access token live only in `.env` (gitignored). Never hardcode, log, or print credentials.
5. **Small, isolated modules over a monolith.** Each phase's logic lives in its own file (`sentiment.py`, `intraday_screening.py`, `spot_validation.py`, `option_confirmation.py`, etc.). Preserve this separation.
6. **Tests are mocked by default.** Unit tests must not depend on live market data or live credentials unless explicitly marked `@pytest.mark.integration` (see `conftest.py`). A test that silently makes a live network/API call without that marker is a bug in the test, not acceptable "thoroughness."

## 4. AI rules (behavioral)

These apply to any AI agent, regardless of vendor:

- **Read before writing.** Read the relevant module(s) and their current tests before changing anything. Do not assume a function's behavior from its name.
- **Do not trust historical status docs at face value.** This repository contains multiple AI-generated "Phase N Complete" / "100% passing" / "PRODUCTION READY" documents from earlier work sessions. Several of these claims did not match the actual repository state when independently verified (e.g., a phase marked "complete" whose code was never wired into `main.py`; a live API call that was never actually tested against the real API and turned out to be broken). **Treat every completion claim as unverified until you have checked it yourself** — run the tests, read the code, or hit the live API if credentials are available. See [PROJECT_STATUS.md](PROJECT_STATUS.md) for the verified-as-of-now state.
- **Verify against the live API when the task concerns data correctness.** Mocked tests can pass while the live API rejects the actual call (this happened — see the Known Incidents section of [PROJECT_STATUS.md](PROJECT_STATUS.md)). If credentials are present in `.env`, use them to confirm real behavior before declaring a data-fetching fix complete.
- **State what you verified vs. what you assumed.** If you could not run the code (no credentials, no network, non-trading day), say so explicitly instead of implying full verification.
- **Ask before scope creep.** If a fix reveals a larger, unrelated issue, report it and ask before fixing it, unless it is trivial and directly in the blast radius of the requested change.
- **Never fabricate strategy rules.** If a rule isn't in the code or in [PRD.md](PRD.md), don't invent one to fill a gap — flag the gap instead.

## 5. Coding rules

- Follow the style already in the touched file (type hints, docstring format, error-handling pattern). Don't introduce a new style in one module.
- Every live Groww API parameter (symbol format, candle interval, exchange/segment) must use the SDK's own constants (`GrowwAPI.CANDLE_INTERVAL_*`, `GrowwAPI.EXCHANGE_NSE`, `GrowwAPI.SEGMENT_CASH`, etc.) — never hand-typed strings. This is a hard rule born from a real incident (see [PROJECT_STATUS.md](PROJECT_STATUS.md) — "Known Incidents").
- New Groww-facing functions must validate the response shape defensively (`isinstance` checks on the response dict and the candles list) and return `None`/skip rather than raise, matching the existing pattern in `scanner.py`, `sentiment.py`, `intraday_screening.py`, `spot_validation.py`.
- No new abstractions, config layers, or "framework" code for a single-use case. Three similar lines beat a premature helper.
- No comments explaining *what* the code does — only *why*, when non-obvious (a workaround, a hidden API constraint, an invariant).
- Any new/changed data-fetching function must ship with a **mocked** unit test that asserts on the actual call arguments passed to the Groww client (symbol, interval, exchange, segment) — not just on the mocked return value. This is the specific gap that let the interval/symbol bug ship undetected; do not reintroduce it.

## 6. Things AI must NEVER change without explicit user approval

- **The strategy rules themselves** (thresholds, RSI ranges, wick %, SMA periods, Hull Suite length, SuperTrend period/multiplier, spread/OI/volume minimums) — these encode the trading strategy, not implementation detail. Changing a threshold is a strategy decision, not a code-quality one. See [PRD.md](PRD.md) §"No additional indicators without approval."
- **Credentials and `.env`** — never read out, log, commit, or transmit their contents.
- **The manual news-verification gate in `main.py`** (`input()` before spot validation) — this is an intentional human checkpoint mandated by the strategy, not a bug to "automate away."
- **Destructive git operations, force-push, history rewrite** — never without explicit, scoped approval for that exact action.
- **Test files that assert against live API contracts** (the `_correct_symbol_and_interval` regression guards) — don't loosen them to "make tests pass"; if the API contract genuinely changed, re-verify live and update deliberately, not reflexively.

## 7. Expected workflow

1. Read this file, then [PROJECT_STATUS.md](PROJECT_STATUS.md) for current state.
2. If the task touches strategy logic, read [PRD.md](PRD.md).
3. If the task touches module boundaries or data flow, read [ARCHITECTURE.md](ARCHITECTURE.md).
4. Make the change, following §5.
5. Run the mocked test suite (`python -m pytest -q`). If the change touches live API interaction and credentials are available, verify live too.
6. Report what was verified vs. assumed.
7. Do not update [CHANGELOG.md](CHANGELOG.md) or [PROJECT_STATUS.md](PROJECT_STATUS.md) yourself unless asked — but do flag that they're now stale, so the user can decide when to refresh them.

## 8. How future AI agents should work on this repository

- Treat this document set (`AI_CONTEXT.md`, `PROJECT_STATUS.md`, `PRD.md`, `ARCHITECTURE.md`, `ROADMAP.md`, `CHANGELOG.md`, `CONTRIBUTING_AI.md`) as the fast path into the project, but always spot-check a claim against the actual code before relying on it for anything consequential — these documents describe a snapshot, and the code is the ground truth.
- When you finish meaningful work, tell the user which of these documents are now out of date (don't silently edit them unless the user asked for documentation maintenance specifically).
- Full contribution mechanics (read order, commit rules, review rules) are in [CONTRIBUTING_AI.md](CONTRIBUTING_AI.md) — read it before making your first change in a new session.

---
*This file is documentation only. It has no effect on runtime behavior and is not imported or executed by any part of the codebase.*
