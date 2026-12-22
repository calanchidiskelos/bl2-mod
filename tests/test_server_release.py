"""Server downloads with synthetic GitHub responses. Never run gh or make connections."""
from dataclasses import replace
from hashlib import sha256
import http.client
from io import BytesIO
import json
from pathlib import Path
import ssl
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import github_release as gh


_NAME = "calanchidiskelos/bl2-mod"
_REPO = "repos/" + _NAME
_API = "https://api.github.com/" + _REPO
_WEB = "https://github.com/" + _NAME + "/releases"
_META = dict(id=1504258493, private=True, full_name=_NAME, url=_API)
_FILE = b"MZ\x00\xff\r\n"
_SETUP = gh.Setup("0.10.2", 99, len(_FILE), sha256(_FILE).hexdigest())
_TOKEN = "github_pat_" + "synthetic" * 8
_CDN = "release-assets.githubusercontent.com"
_SIGNED = f"https://{_CDN}/github-production-release-asset/1504258493/abc?sig=example"


def encode(value):
    return json.dumps(value).encode("utf-8")


def release(version="0.10.2", ident=10):
    tag = "server-v" + version
    name = f"BL2-Mod-Server-{version}.exe"
    asset = dict(id=99, name=name, size=len(_FILE), state="uploaded",
                 content_type="application/octet-stream", digest="sha256:" + _SETUP.digest,
                 url=f"{_API}/releases/assets/99",
                 browser_download_url=f"{_WEB}/download/{tag}/{name}")
    return dict(tag_name=tag, draft=False, prerelease=False, id=ident,
                url=f"{_API}/releases/{ident}", html_url=f"{_WEB}/tag/{tag}", assets=[asset])


class ServerReleaseTests(unittest.TestCase):
    def setUp(self):
        self.api = self.enterContext(patch.object(gh, "_api"))
        self.connect = self.enterContext(patch.object(http.client, "HTTPSConnection"))

    def latest(self, *rows):
        self.api.side_effect = [encode(_META), encode(rows)]
        return gh.latest_server()

    def test_numeric_highest_stable_across_channels_and_pages(self):
        first = [release("0.9.9", 1), dict(release("8.0.0"), draft=True),
                 dict(release("9.0.0"), prerelease=True), release("9.0.1-rc.2"),
                 release("09.0.0"), release("9.0.0+build"), release("9.0.0\n")]
        first += [dict(tag_name=f"v99.1.{i}") for i in range(gh._PAGE_SIZE - len(first))]
        self.api.side_effect = [encode(_META), encode(first), encode([release(), release("0.10.1", 2)])]
        self.assertEqual(gh.latest_server(), _SETUP)
        expected = [_REPO, *[f"{_REPO}/releases?per_page={gh._PAGE_SIZE}&page={i}" for i in (1, 2)]]
        self.assertEqual([c.args[0] for c in self.api.call_args_list], expected)
        self.connect.assert_not_called()

    def test_incomplete_pagination_or_missing_server_never_selects_desktop(self):
        full = encode([dict(tag_name="v1.0.0")] * gh._PAGE_SIZE)
        self.api.side_effect = [encode(_META)] + [full] * gh._MAX_PAGES
        with self.assertRaises(gh.PatchError):
            gh.latest_server()
        self.assertEqual(self.api.call_count, gh._MAX_PAGES + 1)
        with self.assertRaises(gh.PatchError):
            self.latest(dict(tag_name="v0.10.2"), dict(release(), draft=True))

    def test_repo_identity_and_private_flag_rechecked_before_download(self):
        for change in (dict(id=1), dict(id=1504258493.0), dict(private=False), dict(private=1),
                       dict(full_name="different/repo"), dict(url=_API + "-renamed")):
            for operation in (gh.latest_server, lambda: gh.download_server(_SETUP)):
                self.api.side_effect = [encode(dict(_META, **change))]
                with self.subTest(change=change), self.assertRaises(gh.PatchError):
                    operation()

    def test_invalid_or_duplicate_metadata(self):
        for data in (b"{}", b"null", b"[1]", b"\xff", b'[{"a":1,"a":2}]',
                     encode([release(), release()]), encode([dict(release(), draft=0)])):
            self.api.side_effect = [encode(_META), data]
            with self.assertRaises(gh.PatchError):
                gh.latest_server()
        for change in (dict(id=True), dict(id=0), dict(url=_WEB), dict(html_url=_WEB),
                       dict(prerelease=0), dict(assets=[]), dict(assets=[None])):
            with self.subTest(change=change), self.assertRaises(gh.PatchError):
                self.latest(dict(release(), **change))

    def test_wrong_attachments_and_ambiguous_names_fail_closed(self):
        for change in (dict(name="BL2-Mod-Setup-0.10.2.exe"),
                       dict(name="BL2-Mod-Server-0.8.12.exe"), dict(name="../server.exe"),
                       dict(url=_API + "/releases/assets/100"), dict(browser_download_url=_SIGNED),
                       dict(size=0), dict(size=True), dict(size=(32 << 20) + 1), dict(id=True),
                       dict(content_type="text/html"), dict(state="new"), dict(digest=None),
                       dict(digest="sha256:abc"), dict(digest="sha1:" + _SETUP.digest)):
            doc = release()
            doc["assets"][0].update(change)
            with self.subTest(change=change), self.assertRaises(gh.PatchError):
                self.latest(doc)
        doc = release()
        doc["assets"].append(dict(name="notes.txt", id=21))
        self.assertEqual(self.latest(doc), _SETUP)
        for item in (dict(name="more.txt", id=99),
                     dict(name=doc["assets"][0]["name"].upper(), id=101)):
            with self.assertRaises(gh.PatchError):
                self.latest(dict(doc, assets=doc["assets"] + [item]))

    def test_gh_numeric_download_is_bounded_and_authenticated_by_digest(self):
        self.api.side_effect = [encode(_META), _FILE]
        self.assertEqual(gh.download_server(_SETUP), _FILE)
        self.api.assert_called_with(f"{_REPO}/releases/assets/99", len(_FILE), binary=True)
        for data in (_FILE + b"x", _FILE[:-1], _FILE[:-1] + b"!"):
            self.api.side_effect = [encode(_META), data]
            with self.assertRaisesRegex(gh.PatchError, "SHA-256"):
                gh.download_server(_SETUP)
        self.connect.assert_not_called()

    def test_invalid_setup_rejected_before_io(self):
        for value in (None, gh.Release(**vars(_SETUP)), replace(_SETUP, asset_id="../other"),
                      replace(_SETUP, size=1 << 26), replace(_SETUP, digest="missing")):
            with self.assertRaises(gh.PatchError):
                gh.download_server(value)
        self.api.assert_not_called()
        self.connect.assert_not_called()


class ServerTokenTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(gh, "_api", side_effect=AssertionError("unexpected gh")))
        self.connect = self.enterContext(patch.object(http.client, "HTTPSConnection"))
        self.context = self.enterContext(patch.object(ssl, "SSLContext"))

    @staticmethod
    def reply(data=b"", *, status=200, locations=()):
        conn = Mock()
        response = conn.getresponse.return_value
        response.status = status
        response.headers.get_all.return_value = locations
        response.read.side_effect = BytesIO(data).read
        return conn

    def test_token_only_in_api_headers_and_cdn_gets_fresh_request(self):
        conns = [self.reply(encode(_META)), self.reply(encode([release()])),
                 self.reply(encode(_META)), self.reply(status=302, locations=[_SIGNED]), self.reply(_FILE)]
        self.connect.side_effect = conns
        setup = gh.latest_server(_TOKEN)
        self.assertEqual(setup, _SETUP)
        self.assertEqual(gh.download_server(setup, token=_TOKEN), _FILE)
        self.assertEqual([c.args[0] for c in self.connect.call_args_list], ["api.github.com"] * 4 + [_CDN])
        self.context.assert_called_with(ssl.PROTOCOL_TLS_CLIENT)
        self.context.return_value.load_default_certs.assert_called_with()
        for conn in conns:
            conn.close.assert_called_once_with()
            conn.set_debuglevel.assert_called_once_with(0)
            self.assertEqual(conn.request.call_args.args[0], "GET")
            self.assertNotIn(_TOKEN, repr(conn.request.call_args.args))
        for conn in conns[:-1]:
            self.assertEqual(conn.request.call_args.kwargs["headers"]["Authorization"], "Bearer " + _TOKEN)
        self.assertEqual(conns[-1].request.call_args.args[1], _SIGNED.split(_CDN)[1])
        self.assertNotIn("Authorization", conns[-1].request.call_args.kwargs["headers"])
        self.assertNotIn(_TOKEN, repr(conns[-1].request.call_args))

    def test_metadata_redirect_blocked_even_for_signed_cdn(self):
        self.connect.side_effect = [self.reply(status=302, locations=[_SIGNED])]
        with self.assertRaises(gh.PatchError):
            gh.latest_server(_TOKEN)
        self.assertEqual(self.connect.call_count, 1)

    def test_reject_cross_origin_or_ambiguous_redirects(self):
        for urls in ([], [_SIGNED, _SIGNED], [_SIGNED.replace("https:", "http:")],
                     [f"https://{_CDN}.example/file"], [f"https://{_CDN}@example/file"],
                     [f"https://{_CDN}:444/file"], [f"https://{_CDN}//example/file"],
                     [f"https://{_CDN}/a\r\nX: injected"], [_SIGNED + "#fragment"],
                     ["/file"], ["https://api.github.com/file"], ["https://example.com/file"]):
            self.connect.side_effect = [self.reply(encode(_META)), self.reply(status=302, locations=urls)]
            with self.subTest(urls=urls), self.assertRaises(gh.PatchError):
                gh.download_server(_SETUP, _TOKEN)

    def test_disallow_second_redirect_and_limit_binary_bytes(self):
        again = self.reply(status=302, locations=[_SIGNED])
        oversize = self.reply(_FILE + b"!" * 100)
        for conn in (again, oversize):
            self.connect.side_effect = [self.reply(encode(_META)), self.reply(status=302, locations=[_SIGNED]), conn]
            with self.assertRaises(gh.PatchError):
                gh.download_server(_SETUP, _TOKEN)
        oversize.getresponse.return_value.read.assert_called_once_with(len(_FILE) + 1)
        self.connect.side_effect = [self.reply(encode(_META)), self.reply(_FILE)]
        self.assertEqual(gh.download_server(_SETUP, _TOKEN), _FILE)

    def test_invalid_token_never_dispatched(self):
        for token in (_TOKEN + "\r\nBad: header", _TOKEN + " ", "ghp_other", None, 0, _TOKEN * 10):
            with self.assertRaises(gh.PatchError) as error:
                gh.latest_server(token)
            self.assertNotIn(_TOKEN, str(error.exception))
        self.connect.assert_not_called()

    def test_token_http_error_details_not_disclosed(self):
        forbidden = self.reply(_TOKEN.encode(), status=403)
        for value in (forbidden, OSError(_TOKEN), http.client.BadStatusLine(_SIGNED)):
            self.connect.side_effect = [value]
            with self.assertRaises(gh.PatchError) as error:
                gh.latest_server(_TOKEN)
            self.assertNotIn(_TOKEN, str(error.exception))
            self.assertNotIn(_SIGNED, str(error.exception))
        forbidden.getresponse.return_value.read.assert_not_called()
