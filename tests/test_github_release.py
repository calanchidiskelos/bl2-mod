"""Desktop updater tests with synthetic metadata and pipes. Never run gh."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import github_release as gh


_REPO = "calanchidiskelos/bl2-mod"
_PATH = f"repos/{_REPO}/releases"
_API = f"https://api.github.com/{_PATH}"
_WEB = f"https://github.com/{_REPO}/releases"
_ZIP = b"PK\x03\x04\x00\xff\n"
_EXE = b"MZ\x00\xff\r\n"


def fixture():
    def item(name, number, mime, data):
        return dict(id=number, name=name, state="uploaded", content_type=mime,
                    url=f"{_API}/assets/{number}", browser_download_url=f"{_WEB}/download/v0.10.0/{name}",
                    size=len(data), digest="sha256:" + sha256(data).hexdigest())

    return dict(tag_name="v0.10.0", draft=False, prerelease=False, id=1,
                url=f"{_API}/1", html_url=f"{_WEB}/tag/v0.10.0", assets=[
                    item("BL2-Mod-Setup-0.10.0.exe", 20, "application/x-msdownload", _EXE),
                    item("BL2-Mod-0.10.0.zip", 21, "application/zip", _ZIP),
                ])


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.api = self.enterContext(patch.object(gh, "_api"))

    def latest(self, doc, current="0.9.9"):
        self.api.return_value = json.dumps(doc).encode()
        return gh.latest(current)

    def test_numeric_version_both_assets_and_fixed_endpoints(self):
        release = self.latest(fixture())
        self.api.assert_called_once_with(f"{_PATH}/latest", 1 << 20)
        self.assertEqual(release, gh.Release("0.10.0", 21, len(_ZIP), sha256(_ZIP).hexdigest(),
                         gh.Setup("0.10.0", 20, len(_EXE), sha256(_EXE).hexdigest())))
        for asset, data in ((release, _ZIP), (release.setup, _EXE)):
            self.api.return_value = data
            self.assertEqual(gh.download(asset), data)
            self.api.assert_called_with(f"{_PATH}/assets/{asset.asset_id}", len(data), binary=True)
        self.assertEqual(self.latest(fixture(), "0.0.0"), release)
        for current in ("0.10.0", "0.10.1", "1.0.0"):
            self.assertIsNone(self.latest(fixture(), current))

    def test_optional_setup_and_unrelated_attachments(self):
        doc = fixture()
        doc["assets"][0] = dict(id=5, name="notes.txt")
        self.assertIsNone(self.latest(doc).setup)
        doc["assets"].pop()
        with self.assertRaises(gh.PatchError):
            self.latest(doc)

    def test_bad_release_or_nonstable_versions(self):
        for change in (dict(prerelease=True), dict(draft=True), dict(draft=0), dict(id=True),
                       dict(url="https://api.github.com/repos/other/repo/releases/1"),
                       dict(html_url="https://github.com/other/repo/releases/tag/v0.10.0"),
                       dict(assets=[]), dict(assets=None), dict(assets=[None])):
            with self.subTest(change=change), self.assertRaises(gh.PatchError):
                self.latest(dict(fixture(), **change))
        for tag in ("0.10.0", "v0.10.0-beta", "v0.10.0+build", "v0.10.0\n", "v01.0.1",
                    "v١.0.0", "v0.10", "v0.10.0.1", "v1.0.a", 10, None):
            doc = dict(fixture(), tag_name=tag, html_url=f"{_WEB}/tag/{tag}")
            with self.subTest(tag=tag), self.assertRaises(gh.PatchError):
                self.latest(doc)
        for data in (b"", b"\xff", b"[]", b'{"a":1,"a":2}', b'{"draft":true,' +
                     json.dumps(fixture()).encode()[1:]):
            self.api.return_value = data
            with self.assertRaises(gh.PatchError):
                gh.latest("0.1.0")

    def test_asset_metadata_and_duplicates_fail_closed(self):
        for index in (0, 1):
            for change in (dict(digest=None), dict(digest="sha1:" + "a" * 64),
                           dict(digest="sha256:" + "X" * 64), dict(digest="sha256:abc"),
                           dict(state="new"), dict(id=0), dict(id=True), dict(id="21/other"),
                           dict(size=True), dict(size=0), dict(size=3.0),
                           dict(size=((32 if index == 0 else 4) << 20) + 1),
                           dict(content_type="text/html"), dict(url=f"{_API}/assets/987"),
                           dict(browser_download_url=f"{_WEB}/download/v0.9.0/x")):
                doc = fixture()
                doc["assets"][index].update(change)
                with self.subTest(index=index, change=change), self.assertRaises(gh.PatchError):
                    self.latest(doc)
            for change in ({}, dict(id=502, name=fixture()["assets"][index]["name"].upper()),
                           dict(name="different-name.txt")):
                doc = fixture()
                doc["assets"].append(dict(doc["assets"][index], **change))
                with self.assertRaises(gh.PatchError):
                    self.latest(doc)

    def test_setup_mime_variations_and_limits(self):
        for mime in ("application/x-msdownload", "application/x-msdos-program",
                     "application/octet-stream", "application/vnd.microsoft.portable-executable",
                     "application/x-ms-dos-executable"):
            doc = fixture()
            doc["assets"][0].update(content_type=mime, size=32 << 20)
            doc["assets"][1].update(content_type="application/octet-stream", size=4 << 20)
            self.assertEqual(self.latest(doc).setup.size, 32 << 20)

    def test_size_and_digest_checked_against_received_bytes(self):
        release = self.latest(fixture())
        for asset, data in ((release, _ZIP), (release.setup, _EXE)):
            for invalid in (data[:-1], data + b"!", data[:-1] + b"!"):
                self.api.return_value = invalid
                with self.assertRaisesRegex(gh.PatchError, "SHA-256"):
                    gh.download(asset)
        self.api.reset_mock()
        for invalid in (None, replace(release, asset_id="../other"), replace(release, size=5 << 20),
                        replace(release.setup, size=33 << 20), replace(release, digest="broken")):
            with self.assertRaises(gh.PatchError):
                gh.download(invalid)
        self.api.assert_not_called()


class DesktopClientTests(unittest.TestCase):
    def setUp(self):
        self.exe = Path.cwd().parent / "Program Files" / "GitHub CLI" / "gh.exe"
        self.path = self.enterContext(patch.object(gh, "_executable", return_value=self.exe))
        self.popen = self.enterContext(patch.object(gh.subprocess, "Popen"))
        self.proc = self.popen.return_value.__enter__.return_value
        self.proc.wait.return_value = self.proc.poll.return_value = 0
        self.timer = self.enterContext(patch.object(gh, "Timer"))
        self.endpoint = f"{_PATH}/assets/21"

    def test_cli_uses_machine_path_profile_and_private_pipes(self):
        self.proc.stdout = BytesIO(_ZIP)
        with patch.dict(os.environ, {"GH_TOKEN":"sensitive", "GITHUB_TOKEN":"sensitive",
                        "GH_DEBUG":"api", "PATH":"attacker", "GH_HOST":"other.host",
                        "GH_PAGER":"external", "APPDATA":"profile", "GH_CONFIG_DIR":"relative"}):
            self.assertEqual(gh._api(self.endpoint, len(_ZIP), binary=True), _ZIP)
        args, kw = self.popen.call_args
        self.assertEqual(args[0], [str(self.exe), "api", "--hostname", "github.com",
                                   "-H", "Accept:application/octet-stream", self.endpoint])
        self.assertEqual(kw["cwd"], str(self.exe.parent))
        self.assertFalse(kw["shell"])
        self.assertEqual(kw["stdin"], gh.subprocess.DEVNULL)
        self.assertEqual(kw["stderr"], gh.subprocess.DEVNULL)
        self.assertEqual(kw["stdout"], gh.subprocess.PIPE)
        env = kw["env"]
        self.assertFalse(env.keys() & {"GH_TOKEN", "GITHUB_TOKEN", "GH_DEBUG", "PATH", "GH_HOST",
                                       "GH_CONFIG_DIR"})
        self.assertEqual(env["APPDATA"], "profile")
        self.assertEqual(env["GH_PROMPT_DISABLED"], "1")
        self.assertEqual(env["GH_PAGER"], "")
        self.timer.assert_called_once_with(60, self.proc.kill)
        self.timer.return_value.cancel.assert_called_once()

    def test_cli_stops_excess_data_without_buffering_the_rest(self):
        self.proc.stdout = BytesIO(b"X" * 512)
        self.proc.poll.return_value = None
        with self.assertRaises(gh.PatchError):
            gh._api(self.endpoint, 20, binary=True)
        self.assertEqual(self.proc.stdout.tell(), 21)
        self.proc.kill.assert_called_once()
        self.timer.return_value.cancel.assert_called_once()

    def test_failed_or_timed_out_cli_never_discloses_output(self):
        self.proc.stdout = BytesIO(b"sensitive")
        self.proc.wait.return_value = 1
        self.timer.return_value.start.side_effect = self.proc.kill
        with self.assertRaises(gh.PatchError) as error:
            gh.latest("0.0.0")
        self.assertNotIn("sensitive", str(error.exception))
        self.timer.assert_called_once_with(20, self.proc.kill)
        self.proc.kill.assert_called_once()
        self.assertEqual(self.popen.call_args.args[0][-2:], ["github.com", f"{_PATH}/latest"])
        self.popen.side_effect = PermissionError("sensitive")
        with self.assertRaises(gh.PatchError) as error:
            gh.latest("0.0.0")
        self.assertNotIn("sensitive", str(error.exception))


class PathTests(unittest.TestCase):
    def test_configured_machine_directory_only_and_no_links(self):
        registry = MagicMock(REG_SZ=1)
        program = Path.cwd().parent / "Program Files"
        expected = program / "GitHub CLI" / "gh.exe"
        registry.QueryValueEx.return_value = str(program), 1
        self.enterContext(patch.dict(sys.modules, winreg=registry))
        self.enterContext(patch.dict(os.environ, ProgramFiles="someone-else"))
        check = self.enterContext(patch.object(gh.save_backup, "_directory", return_value=expected.parent))
        info = MagicMock(st_size=1, st_nlink=1, st_mode=0o100755, st_file_attributes=0)
        self.enterContext(patch.object(Path, "lstat", return_value=info))
        self.enterContext(patch.object(Path, "resolve", return_value=expected))
        self.assertEqual(gh._executable(), expected)
        check.assert_called_once_with(expected.parent)
        info.st_file_attributes = 0x400
        with self.assertRaises(gh.PatchError):
            gh._executable()
        check.side_effect = ValueError("untrusted")
        with self.assertRaises(gh.PatchError):
            gh._executable()
