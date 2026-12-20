"""HTTPS validation with synthetic replies only. Never connect during tests."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from urllib.error import URLError
from urllib.request import Request

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import local_sdk as sdk
from deathtrap import PatchError


class Reply(BytesIO):
    def __init__(self, data, status=200, length=None):
        super().__init__(data)
        self.headers = {"Content-Length": length} if length else {}
        self.status = status

    def geturl(self):
        return "https://release-assets.githubusercontent.com/download"


class DownloadTests(unittest.TestCase):
    def setUp(self):
        self.data = b"fixture" * 25000
        self.enterContext(patch.object(sdk, "_SIZE", len(self.data)))
        self.enterContext(patch.object(sdk, "_DIGEST", sha256(self.data).hexdigest()))
        self.connect = self.enterContext(patch.object(sdk, "build_opener")).return_value.open

    def test_exact_release_and_limited_response(self):
        self.connect.return_value = Reply(self.data, length=str(len(self.data)))
        self.assertEqual(sdk._fetch(), self.data)
        req = self.connect.call_args.args[0]
        self.assertEqual(req.full_url, "https://github.com/bl-sdk/willow2-mod-manager/releases/download/v3.8/willow2-sdk.zip")
        self.assertTrue(self.connect.call_args.kwargs["timeout"] > 0)
        self.assertTrue(self.connect.return_value.closed)

    def test_reject_short_long_wrong_or_partial_replies(self):
        for reply in (Reply(self.data[:-1]), Reply(self.data + b"extra"),
                      Reply(self.data, status=206), Reply(self.data, length="1"),
                      Reply(b"x" * len(self.data))):
            self.connect.return_value = reply
            with self.assertRaises(PatchError):
                sdk._fetch()
            self.assertTrue(reply.closed)

    def test_redirect_cannot_leave_official_https_sites(self):
        follow = sdk._ReleaseRedirect().redirect_request
        args = (Request(sdk._URL), None, 302, "", {})
        for url in ("http://github.com/download", "file:///unexpected", "https://github.com.evil.invalid",
                    "https://github.com@evil.invalid", "https://example.com/download"):
            with self.subTest(url=url), self.assertRaises(PatchError):
                follow(*args, url)
        url = Reply(b"").geturl()
        self.assertEqual(follow(*args, url).full_url, url)

    def test_network_failure_can_be_retried_without_exposing_urls(self):
        self.connect.side_effect = URLError("temporary link and query string")
        with self.assertRaisesRegex(PatchError, "F5") as error:
            sdk._fetch()
        self.assertNotIn("query", str(error.exception))

    def test_overall_deadline(self):
        self.connect.return_value = Reply(self.data)
        with patch.object(sdk.time, "monotonic", side_effect=[0, 121]):
            with self.assertRaisesRegex(PatchError, "F5"):
                sdk._fetch()
