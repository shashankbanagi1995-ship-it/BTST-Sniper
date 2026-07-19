"""Morning exit-runner entry point (Phase 7).

Meant to be invoked once each trading-day morning, ideally between 09:15
and 09:20 IST, to execute (or, in dry-run, log) every position entered the
previous trading day via main.py. This is the second half of the BTST
round trip -- main.py only handles entry and records the exit obligation
in PendingExitStore; nothing runs the actual exit check on its own.

No scheduler exists yet (see ROADMAP.md Phase 8) -- run this manually each
morning, or wire it into an external cron / Windows Task Scheduler entry
yourself. Safe to run more than once or before the window opens: entries
not yet due are simply left pending for the next run.
"""

from groww_connection import GrowwConnectionError, connect
from scanner import CONFIG
from execution import PendingExitStore, run_pending_exits


def main() -> int:
    try:
        client = connect()
    except GrowwConnectionError as error:
        print(f"✗ Groww connection failed: {error}")
        return 1

    store = PendingExitStore(CONFIG.get("PENDING_EXIT_STORE_PATH", "pending_exits.json"))
    pending_before = store.pending()

    if not pending_before:
        print("No pending exits recorded -- nothing to do.")
        return 0

    print(f"{len(pending_before)} pending exit(s) on file. Checking exit windows...")
    print()

    results = run_pending_exits(client, CONFIG, store=store)

    if not results:
        print("None due yet -- their exit windows haven't opened. Re-run closer to 09:15.")
        return 0

    print()
    print(f"Executed/logged {len(results)} exit(s).")
    dry_run = CONFIG.get("DRY_RUN", True)
    if dry_run:
        print("DRY_RUN is True -- these were logged only, no real order was placed.")

    still_pending = store.pending()
    if still_pending:
        print(f"{len(still_pending)} entr(y/ies) still awaiting their exit window.")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
