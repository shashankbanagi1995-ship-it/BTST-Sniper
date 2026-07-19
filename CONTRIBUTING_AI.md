# Contributing (AI Agents) — BTST Sniper

This file governs how **any AI coding agent** — Claude Code, ChatGPT/Codex, GitHub Copilot, Gemini, or otherwise — should work in this repository. It is the operational companion to [AI_CONTEXT.md](AI_CONTEXT.md); read that first for the *why*, this file for the *how*.

---

## 1. Read order

Before making any change, read in this order — stop early if the task is narrow enough that later documents aren't relevant:

1. **[AI_CONTEXT.md](AI_CONTEXT.md)** — always, every session. Two-minute orientation and hard rules.
2. **[PROJECT_STATUS.md](PROJECT_STATUS.md)** — always. Tells you what's actually implemented vs. planned *right now*, and current blockers — don't rediscover these from scratch.
3. **[PRD.md](PRD.md)** — if the task touches strategy logic (thresholds, rules, entry/exit/risk, indicators).
4. **[ARCHITECTURE.md](ARCHITECTURE.md)** — if the task touches module boundaries, data flow, or configuration.
5. **[ROADMAP.md](ROADMAP.md)** — if the task is about sequencing ("should I do X before Y").
6. **[CHANGELOG.md](CHANGELOG.md)** — if you need to know *when* or *why* something changed.
7. **The actual module(s) and their test file(s)** — always, no matter how well-documented the task seems. Documentation describes a snapshot; the code is ground truth. See [AI_CONTEXT.md](AI_CONTEXT.md) §4 for why this project specifically has a history of documentation overstating what was actually verified.

## 2. Coding standards

- Match the existing style in the file you're editing (type hints, docstring format, defensive-return-`None`-on-error pattern). Don't introduce a new paradigm in one module.
- Every Groww API call must use SDK constants for enum-like parameters (`GrowwAPI.CANDLE_INTERVAL_*`, `EXCHANGE_NSE`, `SEGMENT_CASH`) — never hand-typed strings. This is not a style preference; a hand-typed `'5min'` broke the live pipeline in production-equivalent code (see [CHANGELOG.md](CHANGELOG.md), 2026-07-19).
- New symbol/response-shape handling must validate defensively (`isinstance` checks) and return `None`/skip on malformed input, matching `scanner.py`/`sentiment.py`/`intraday_screening.py`/`spot_validation.py`. Never let one symbol's bad data raise out of a batch scan.
- No new abstractions, frameworks, or config layers for a single use case. This codebase is intentionally simple (flat modules, one shared `CONFIG` dict, no ORM/DB/queue) — keep it that way unless a phase in [ROADMAP.md](ROADMAP.md) explicitly calls for more structure.
- No comments explaining *what* code does. Only *why*, when it's genuinely non-obvious (a workaround, an API quirk, an invariant that would otherwise cause a future regression).
- Don't touch `README.md`'s user-facing instructions as a side effect of an unrelated change — flag that it's stale (it currently is; see [PROJECT_STATUS.md](PROJECT_STATUS.md)) rather than silently rewriting it mid-task.

## 3. Testing rules

- **Every new or changed Groww-facing function needs a mocked unit test that asserts on the actual call arguments** (symbol, interval, exchange, segment) — not just on the mocked return value. A test that returns canned data regardless of input cannot catch a wrong parameter; this is exactly how the interval/symbol bug above shipped undetected for as long as it did.
- Unit tests must not require live credentials or network access, **except** tests explicitly marked `@pytest.mark.integration` (see `conftest.py`) — those auto-skip when `.env` has no credentials, so they never break a contributor's local run or a credential-less CI.
- Before declaring a live-data-collection fix complete, verify it against the **real** Groww API if credentials are available (`.env` in this repo currently has valid credentials). Mocked tests passing is necessary but not sufficient — see the incident in [CHANGELOG.md](CHANGELOG.md) where all mocked tests passed while the live API rejected the call outright.
- Run `python -m pytest -q` before handing back any change. Report the exact pass/fail count — don't say "tests pass" without having run them in this session.
- If a test is already failing before your change and it's out of scope, say so explicitly rather than silently leaving it (or silently fixing it without mentioning the scope expansion).

## 4. Review rules

- State explicitly what you **verified** (ran, tested, confirmed live) vs. what you **assumed** (inferred from reading code, couldn't test due to missing credentials/market hours/network).
- If a fix touches a shared file (`scanner.py`'s `CONFIG`, `indicators.py`), check every caller, not just the one that prompted the change.
- Flag any discrepancy you find between this documentation set and the actual code — don't silently "fix" the documentation to match without telling the user, and don't silently trust the documentation over the code.
- Before wiring Phase 4 into `main.py` (the next planned major change per [ROADMAP.md](ROADMAP.md)), review the exact hand-off contract in `option_confirmation.Phase4Handoff` and confirm what data `main.py` needs to start forwarding (Phase 3 currently fetches 5-min candles and discards them — see [ARCHITECTURE.md](ARCHITECTURE.md) §5.2).

## 5. Commit rules

- Only commit when the user explicitly asks. This repository has 5 commits and a working tree with substantial uncommitted/untracked work spanning multiple sessions — do not assume "the change works" implies "commit it."
- Never use `--amend`, force-push, or history rewrite on this repository without explicit, scoped approval for that exact action.
- Commit messages should describe *why*, matching the existing history's phase-labeled style (e.g., `Phase 3: ...`) where the change fits an existing phase, or plainly describing the fix otherwise (e.g., a bug-fix commit doesn't need a fabricated phase label).
- Don't stage `.env`, `.coverage`, or `__pycache__`/`.pytest_cache` contents.

## 6. When to ask questions

Ask before proceeding when:
- A fix would require changing a **strategy rule** (any threshold, period, or indicator in [PRD.md](PRD.md) §5) — this requires explicit product-owner approval per [PRD.md](PRD.md) §11, not just correctness review.
- You discover a bug or gap outside the current task's blast radius — report it, propose a fix, and wait, rather than expanding scope unilaterally (this document set exists partly because prior sessions accumulated a lot of unrequested exploratory scripts and status documents alongside requested work).
- The legacy Phase 2 scanner's disposition comes up (keep as an alternate mode vs. remove) — this is a product decision, not a cleanup call an agent should make alone.
- You're about to run something against the **live** Groww API and are unsure whether that's welcome in the current context (e.g., a CI run, a shared credential) — confirm first; a local session with the user's own `.env` present is generally fine for verification, per this session's practice.
- A historical status document (`PHASE*_COMPLETE.md`, etc.) claims something is "done" or "100% passing" and you're about to rely on that claim for a decision — verify it yourself first; several such claims in this repository did not match the actual code when checked (see [AI_CONTEXT.md](AI_CONTEXT.md) §4).

Don't ask when the answer is already unambiguous from [PROJECT_STATUS.md](PROJECT_STATUS.md) or a direct code/test check you're capable of running yourself.

## 7. What NOT to modify

- **Credentials** (`.env` contents) — never read them out, log them, or transmit them anywhere.
- **The manual news-verification gate** in `main.py` (the `input()` prompt) — this is a deliberate strategy checkpoint, not a UX rough edge to smooth over.
- **Strategy thresholds and indicator choices** in `scanner.py`'s `CONFIG` and in `PRD.md` §5 — without the approval process in `PRD.md` §11.
- **Regression-guard test assertions** on exact API call arguments (the `*_correct_symbol_and_interval` tests) — don't loosen these to make a test pass; if the Groww API contract genuinely changed, re-verify live and update deliberately.
- **This documentation set's provenance framing** — in particular, [PRD.md](PRD.md)'s note that its strategy description is reconstructed from this repository's code, not transcribed from an external authoritative document. Don't strengthen that claim to sound more authoritative than it is.
- **Git history** — no rewriting, force-pushing, or amending without explicit scoped approval (see §5).

## 8. Strategy alignment requirements

Every change to code that implements a rule in [PRD.md](PRD.md) §5 (Complete Strategy Rules) must:

1. **Trace back to a specific PRD rule.** If you can't point to which rule a code change implements or fixes, stop and check whether it's actually a strategy change in disguise (see §6).
2. **Not introduce a new indicator or signal** without the explicit approval process in [PRD.md](PRD.md) §11. This includes seemingly-helpful additions (a volume filter, a volatility filter, a sentiment score) — if it affects entry/exit/confirmation decisions and isn't already in §5, it needs sign-off first.
3. **Preserve the "all rules must pass" semantics.** No stage in the current strategy uses partial credit or weighted scoring; a change that introduces a scoring threshold instead of a hard pass/fail gate is a strategy change, not a refactor.
4. **Keep Phase boundaries intact** unless the task is explicitly about restructuring them (e.g., the planned Phase 4 wiring in [ROADMAP.md](ROADMAP.md)). Don't, for example, fold `spot_validation.py`'s logic into `intraday_screening.py` "for simplicity" — the phase separation mirrors the strategy's own time-boxed stages (§5 of [PRD.md](PRD.md)) and existing tests assume it.
5. **Update [PRD.md](PRD.md) in the same change** if the task is an approved strategy change — don't let code and PRD drift apart. If you update PRD.md, also check whether [ARCHITECTURE.md](ARCHITECTURE.md), [PROJECT_STATUS.md](PROJECT_STATUS.md), and [CHANGELOG.md](CHANGELOG.md) need corresponding updates, and flag that to the user rather than silently editing all of them.

---
*Cross-references: [AI_CONTEXT.md](AI_CONTEXT.md) (why these rules exist) · [PRD.md](PRD.md) (the strategy itself) · [ARCHITECTURE.md](ARCHITECTURE.md) (the system these rules apply to) · [PROJECT_STATUS.md](PROJECT_STATUS.md) (what's true right now) · [ROADMAP.md](ROADMAP.md) (what's coming) · [CHANGELOG.md](CHANGELOG.md) (what already happened).*
