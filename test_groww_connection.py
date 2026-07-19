"""Tests for Groww connection setup."""

import os
import unittest
from unittest.mock import patch

from groww_connection import GrowwConnectionError, get_credentials, retry
from universe import extract_nse_fno_symbols


class GrowwConnectionTests(unittest.TestCase):
    def test_missing_credentials_explains_the_fix(self):
        with patch.dict(os.environ, {}, clear=True), patch("groww_connection.load_env_file"):
            with self.assertRaisesRegex(GrowwConnectionError, "Copy .env.example"):
                get_credentials()

    def test_environment_credentials_are_read(self):
        with patch.dict(
            os.environ,
            {"GROWW_API_KEY": "key", "GROWW_API_SECRET": "secret"},
            clear=True,
        ), patch("groww_connection.load_env_file"):
            self.assertEqual(get_credentials(), ("key", "secret"))

    def test_retry_succeeds_after_a_temporary_failure(self):
        calls = 0

        def operation():
            nonlocal calls
            calls += 1
            if calls == 1:
                raise RuntimeError("temporary outage")
            return "connected"

        with patch("groww_connection.time.sleep"):
            self.assertEqual(retry(operation), "connected")
        self.assertEqual(calls, 2)

    def test_retry_has_a_clear_final_error(self):
        with patch("groww_connection.time.sleep"):
            with self.assertRaisesRegex(GrowwConnectionError, "after 3 attempts"):
                retry(lambda: (_ for _ in ()).throw(RuntimeError("offline")))

    def test_extracts_unique_nse_fno_underlyings(self):
        instruments = [
            # RELIANCE has a real NSE CASH 'EQ' listing, so it qualifies.
            {"exchange": "NSE", "segment": "CASH", "trading_symbol": "RELIANCE", "instrument_type": "EQ"},
            {"exchange": "NSE", "segment": "FNO", "underlying_symbol": "RELIANCE"},
            {"exchange": "NSE", "segment": "FNO", "underlying_symbol": "RELIANCE"},
            # TCS has no NSE CASH 'EQ' listing in this fixture, so it's excluded
            # (see test_universe.py for full coverage of this filter's cases).
            {"exchange": "NSE", "segment": "CASH", "underlying_symbol": "TCS"},
            {"exchange": "BSE", "segment": "FNO", "underlying_symbol": "TCS"},
            {"exchange": "NSE", "segment": "FNO", "underlying_symbol": None},
        ]

        self.assertEqual(extract_nse_fno_symbols(instruments), ["RELIANCE"])


if __name__ == "__main__":
    unittest.main()
