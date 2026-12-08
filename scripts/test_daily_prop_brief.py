"""Offline tests for daily_prop_brief.py. Run: python scripts/test_daily_prop_brief.py"""
import io
import json
import os
import sys
import unittest
import urllib.error
from unittest import mock

sys.path.insert(0, os.path.dirname(__file__))
os.environ.setdefault("TELEGRAM_BOT_TOKEN", "test-token")
os.environ.setdefault("TELEGRAM_CHAT_ID", "test-chat")
import daily_prop_brief as b  # noqa: E402


def _klines(n=50, price=100000.0):
    return [[i, str(price), str(price * 1.01), str(price * 0.99), str(price), "1"] for i in range(n)]


class FakeResp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def fake_urlopen(blocked_hosts):
    def _open(req, timeout=10):
        url = req.full_url if hasattr(req, "full_url") else req
        if "api.telegram.org" in url:
            return FakeResp(b'{"ok": true}')
        for h in blocked_hosts:
            if h in url:
                raise urllib.error.HTTPError(url, 451, "Unavailable For Legal Reasons", {}, None)
        return FakeResp(json.dumps(_klines()).encode())
    return _open


class BriefTests(unittest.TestCase):
    def setUp(self):
        b._good_host = None
        b._source_used.clear()

    def test_falls_back_when_binance_com_returns_451(self):
        with mock.patch("urllib.request.urlopen", fake_urlopen(["data-api.binance.vision", "api.binance.com"])):
            s = b.analyze_structure("BTCUSDT")
        self.assertIsNotNone(s)
        self.assertAlmostEqual(s["current_price"], 100000.0)
        self.assertEqual(b._good_host, "api.binance.us")

    def test_presession_brief_does_not_crash_when_all_sources_fail(self):
        all_hosts = [h for h, _ in b.KLINE_SOURCES]
        with mock.patch("urllib.request.urlopen", fake_urlopen(all_hosts)):
            msg = b.generate_presession_brief()
        self.assertIn("PRE-SESSION", msg)
        self.assertIn("unavailable", msg.lower())

    def test_night_review_says_so_when_all_sources_fail(self):
        all_hosts = [h for h, _ in b.KLINE_SOURCES]
        with mock.patch("urllib.request.urlopen", fake_urlopen(all_hosts)):
            msg = b.generate_night_review()
        self.assertIn("unavailable", msg.lower())


if __name__ == "__main__":
    unittest.main(verbosity=2)
