import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import fetch_complete_tweets as fetch


class SearchTest(unittest.TestCase):
    def test_bounded_archive(self):
        with tempfile.TemporaryDirectory() as root, patch.object(fetch, "get_session") as session:
            users = Path(root, "users")
            users.write_text("alice\n")
            out = Path(root, "archive")
            argv = ["fetch", "--blipbird", "--usernames", str(users), "--out", str(out),
                    "--failed_out", str(out) + ".failed", "--start", "2026-01-01",
                    "--until", "2026-01-01", "--workers", "1"]
            get = session.return_value.get
            get.return_value.status_code = 200
            get.return_value.json.side_effect = [
                {"tweets": [{"id": "2"}], "has_next_page": True, "next_cursor": "a+/="},
                {"tweets": [{"id": "2"}, {"id": "1"}], "has_next_page": False},
            ]
            with patch.dict(os.environ, BLIPBIRD_API_KEY="new", TWITTERAPI_IO_KEY="old"), \
                    patch.object(sys, "argv", argv):
                fetch.main()
            self.assertEqual({json.loads(x)["tweet"]["id"] for x in out.read_text().splitlines()}, {"1", "2"})
            self.assertEqual(get.call_count, 2)
            for call, cursor in zip(get.call_args_list, ["", "a+/="]):
                self.assertEqual(call.args[0], "https://api.blipbird.com/twitter/tweet/advanced_search")
                self.assertEqual(call.kwargs["headers"], {"X-API-Key": "new"})
                self.assertFalse(call.kwargs["allow_redirects"])
                self.assertEqual(call.kwargs["params"], {
                    "query": "from:alice since:2026-01-01 until:2026-01-02",
                    "queryType": "Latest", "cursor": cursor,
                })

    def test_no_accidental_backfill(self):
        argv = ["fetch", "--usernames", "unused", "--blipbird"]
        dates = ["--start", "2026-01-01", "--until", "2026-01-01"]
        with patch.object(fetch, "get_session") as session, patch("sys.stderr"):
            for key, args in [("", dates), ("new", []), ("new", dates + ["--api_key", "old"])]:
                with patch.dict(os.environ, BLIPBIRD_API_KEY=key, TWITTERAPI_IO_KEY="old"), \
                        patch.object(sys, "argv", argv + args), self.assertRaises(SystemExit):
                    fetch.main()
            session.assert_not_called()

    def test_legacy_key_stays_on_legacy_host_and_errors_are_not_empty_pages(self):
        with patch.object(fetch, "get_session") as session:
            get = session.return_value.get
            get.return_value.status_code = 200
            get.return_value.json.return_value = {"status": "error"}
            fetch.search_fetch_page("old", "query", "", Mock(), 10)
            self.assertEqual(get.call_args.args[0], fetch.BASE_URL + fetch.SEARCH_ENDPOINT)
            self.assertEqual(get.call_args.kwargs["headers"], {"X-API-Key": "old"})
            with self.assertRaises(RuntimeError):
                fetch.search_fetch_page(fetch.BlipbirdKey("new"), "query", "", Mock(), 10)
            self.assertEqual(get.call_count, 2)
