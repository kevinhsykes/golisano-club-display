"""tools/snapshot_quotes.py: a short dropout of the line does not stop the price refresh."""
import http.client
import io
import sys
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import snapshot_quotes as sq  # noqa: E402

GONE = http.client.RemoteDisconnected("Remote end closed connection without response")
REFUSED = urllib.error.HTTPError("u", 404, "Not Found", {}, None)


class Fetch(unittest.TestCase):
    def calls(self, *answers):
        """(the price or the name of the error, how often it asked)"""
        answers = [io.BytesIO(b'{"chart":{"result":[{"meta":{"regularMarketPrice":1.5}}]}}') if a == "ok" else a
                   for a in answers]
        with mock.patch.object(sq.urllib.request, "urlopen", side_effect=answers) as asked, \
             mock.patch.object(sq.time, "sleep"):
            try:
                got = sq.yahoo("X")["regularMarketPrice"]
            except OSError as e:
                got = type(e).__name__
        return got, asked.call_count

    def test_asks_again_after_a_dropout_but_not_after_an_answer(self):
        for answers, want in (((GONE, TimeoutError(), "ok"), (1.5, 3)),
                              ((GONE, GONE, GONE), ("RemoteDisconnected", 3)),
                              ((REFUSED,), ("HTTPError", 1))):
            with self.subTest(want=want):
                self.assertEqual(self.calls(*answers), want)
