"""Telegram protocol fixtures and a memory-only fake of Windows Credential Manager."""
import ctypes
from dataclasses import FrozenInstanceError
from io import BytesIO
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import telegram_bot as bot


_TOKEN = "123456789:" + "synthetic_" * 3 + "abc-Z"
_CODE = "c0deAbcd9876"
_ID = (1 << 40) + 23456
_CONFIG = bot.Config(_TOKEN, _ID)
_TEXT = "Due giocatori in partita. Città – prova."


def incoming(ident=_ID, **changes):
    message = {"chat": {"type": "private", "id": ident}, "text": "/start " + _CODE,
               "from": {"id": ident, "is_bot": False}}
    message.update(changes)
    return {"message": message}


class OfflineTests(unittest.TestCase):
    def setUp(self):
        self.connect = self.enterContext(patch.object(bot.http.client, "HTTPSConnection"))
        self.context = self.enterContext(patch.object(bot.ssl, "SSLContext"))
        self.dll = self.enterContext(patch.object(ctypes, "WinDLL", create=True))
        self.last_error = self.enterContext(patch.object(ctypes, "get_last_error", create=True))

    def expect_error(self, function, *args):
        with self.assertRaises(bot.BotError) as caught:
            function(*args)
        for secret in (_TOKEN, str(_ID), _CODE, _TEXT):
            self.assertNotIn(secret, str(caught.exception))
            self.assertNotIn(secret, repr(caught.exception))
        return str(caught.exception)


class CredentialTests(OfflineTests):
    def setUp(self):
        super().setUp()
        self.vault = self.dll.return_value
        self.vault.CredWriteW.return_value = True
        self.vault.CredDeleteW.return_value = True

    def tearDown(self):
        self.connect.assert_not_called()

    def read_blob(self, blob, **changes):
        data = (ctypes.c_ubyte * len(blob)).from_buffer_copy(blob)
        fields = dict(Type=1, Persist=2, TargetName=bot._TARGET, CredentialBlobSize=len(blob),
                      CredentialBlob=data)
        fields.update(changes)
        cred = bot._Credential(**fields)

        def fake_read(target, kind, flags, output):
            self.assertEqual((target, kind, flags), (bot._TARGET, 1, 0))
            ptr = ctypes.cast(output, ctypes.POINTER(ctypes.POINTER(bot._Credential)))
            ptr[0] = ctypes.pointer(cred)
            return True

        self.vault.CredReadW.side_effect = fake_read

    def test_config_immutable_redacted_and_validated(self):
        self.assertNotIn(_TOKEN, repr(_CONFIG))
        self.assertNotIn(str(_ID), str(_CONFIG))
        with self.assertRaises(FrozenInstanceError):
            _CONFIG.chat_id = 1
        for invalid in (True, 0, -1, 1 << 52, float(_ID), str(_ID)):
            self.expect_error(bot.Config, _TOKEN, invalid)
        self.expect_error(bot.save, None)
        self.dll.assert_not_called()

    def test_single_generic_local_credential_roundtrip_and_delete(self):
        def fake_write(value, flags):
            self.assertEqual(flags, 0)
            cred = ctypes.cast(value, ctypes.POINTER(bot._Credential)).contents
            self.assertEqual((cred.TargetName, cred.Type, cred.Persist), (bot._TARGET, 1, 2))
            self.assertNotIn(_TOKEN, cred.UserName)
            self.assertNotIn(str(_ID), cred.UserName)
            self.assertIsNone(cred.Comment)
            self.read_blob(ctypes.string_at(cred.CredentialBlob, cred.CredentialBlobSize))
            return True

        self.vault.CredWriteW.side_effect = fake_write
        bot.save(_CONFIG)
        self.assertEqual(bot.load(), _CONFIG)
        bot.forget()
        self.vault.CredDeleteW.assert_called_once_with(bot._TARGET, 1, 0)
        self.vault.CredWriteW.assert_called_once()
        self.vault.CredReadW.assert_called_once()
        self.vault.CredFree.assert_called_once()
        self.dll.assert_called_with("advapi32", use_last_error=True)

    def test_missing_credential_idempotent_forget_and_other_errors(self):
        self.vault.CredReadW.return_value = self.vault.CredDeleteW.return_value = False
        self.last_error.return_value = 1168
        self.assertIsNone(bot.load())
        self.assertIsNone(bot.forget())
        self.last_error.return_value = 5
        self.vault.CredWriteW.return_value = False
        self.expect_error(bot.load)
        self.expect_error(bot.forget)
        self.expect_error(bot.save, _CONFIG)
        self.vault.CredFree.assert_not_called()

    def test_malformed_credential_always_freed_and_never_deleted(self):
        blob = (_TOKEN + "\n" + str(_ID)).encode("ascii")
        for value in (b"", b"\xff", b"no-delimiter", blob + b"\n", blob + b"x",
                      b"bad-token\n42", b"!" * 257):
            self.read_blob(value)
            self.expect_error(bot.load)
        for change in (dict(Type=2), dict(Persist=3), dict(TargetName="other"),
                       dict(CredentialBlob=None)):
            self.read_blob(blob, **change)
            self.expect_error(bot.load)
        self.assertEqual(self.vault.CredFree.call_count, 11)
        self.vault.CredDeleteW.assert_not_called()
        self.vault.CredWriteW.assert_not_called()

    def test_windows_errors_are_sanitized(self):
        self.dll.side_effect = OSError(_TOKEN)
        self.expect_error(bot.save, _CONFIG)
        self.expect_error(bot.load)
        self.expect_error(bot.forget)


class TelegramTests(OfflineTests):
    def setUp(self):
        super().setUp()
        self.conn = self.connect.return_value

    def tearDown(self):
        self.dll.assert_not_called()

    def respond(self, result=None, *, status=200, raw=None):
        if raw is None:
            raw = json.dumps({"ok": True, "result": result}).encode()
        self.reply = Mock(status=status)
        self.reply.read.side_effect = BytesIO(raw).read
        self.conn.getresponse.return_value = self.reply

    def request_body(self, method):
        self.context.assert_called_once_with(bot.ssl.PROTOCOL_TLS_CLIENT)
        self.context.return_value.load_default_certs.assert_called_once_with()
        self.connect.assert_called_once_with("api.telegram.org", timeout=6, context=self.context.return_value)
        self.conn.set_debuglevel.assert_called_once_with(0)
        self.conn.request.assert_called_once()
        args, kwargs = self.conn.request.call_args
        self.assertEqual(args, ("POST", f"/bot{_TOKEN}/{method}"))
        self.assertEqual(kwargs["headers"]["Content-Type"], "application/json")
        self.assertNotIn(_TOKEN, repr(kwargs))
        self.conn.close.assert_called_once_with()
        return json.loads(kwargs["body"])

    def test_discovery_only_reads_no_offset_or_webhook_changes(self):
        self.respond([incoming(88, text="/start unrelated"), incoming(), incoming()])
        self.assertEqual(bot.discover(_TOKEN, _CODE), _CONFIG)
        self.assertEqual(self.request_body("getUpdates"), {"limit": 100, "timeout": 0})

    def test_exact_private_human_command_only(self):
        examples = [incoming(text=value) for value in (
            _CODE, "/start " + _CODE.lower(), "/start  " + _CODE, "/start " + _CODE + "\n",
            "/start@other " + _CODE, "/start " + _CODE + " extra", "/start", None)]
        examples += [incoming(chat=dict(type=t, id=_ID)) for t in ("group", "supergroup", "channel")]
        examples += [incoming(**{"from": sender}) for sender in (
            None, dict(id=_ID), dict(id=_ID, is_bot=True), dict(id=_ID, is_bot=0),
            dict(id=45, is_bot=False), dict(id=float(_ID), is_bot=False))]
        examples += [incoming(ident=value) for value in (-100, True, 0, 1 << 52, str(_ID))]
        examples += [{"edited_message": incoming()["message"]}, {"channel_post": incoming()["message"]}]
        self.respond(examples)
        self.expect_error(bot.discover, _TOKEN, _CODE)

    def test_legacy_and_current_forwards_and_indirect_senders_ignored(self):
        examples = [incoming(**{key: True}) for key in (
            "forward_origin", "forward_from", "forward_date", "forward_from_chat",
            "forward_sender_name", "forward_signature", "forward_from_message_id",
            "is_automatic_forward", "sender_chat", "sender_business_bot", "via_bot",
            "edit_date", "business_connection_id")]
        self.respond(examples)
        self.expect_error(bot.discover, _TOKEN, _CODE)

    def test_ambiguous_or_unbounded_batch_never_pairs(self):
        for result in ([], [incoming(), incoming(13)], [incoming()] * 100, [None], {}, None):
            self.respond(result)
            self.expect_error(bot.discover, _TOKEN, _CODE)

    def test_invalid_inputs_never_reach_telegram(self):
        for token in (_TOKEN + "/", _TOKEN + "\n", "short", "bot" + _TOKEN,
                      _TOKEN + "?method=foo", _TOKEN + "\r\nX: injected", None):
            self.expect_error(bot.discover, token, _CODE)
        for code in ("", "abc", _CODE + "\n", "z" * 12, 123, None):
            self.expect_error(bot.discover, _TOKEN, code)
        for text in ("", " \n", None, "\0", "y" * 4097):
            self.expect_error(bot.send, _CONFIG, text)
        self.expect_error(bot.send, None, _TEXT)
        self.connect.assert_not_called()

    def test_send_to_verified_chat_once_plain_text(self):
        self.respond(dict(message_id=7, chat=dict(type="private", id=_ID)))
        self.assertIsNone(bot.send(_CONFIG, _TEXT))
        self.assertEqual(self.request_body("sendMessage"), dict(
            chat_id=_ID, text=_TEXT, link_preview_options={"is_disabled": True}))

    def test_receipt_must_match_private_chat_and_positive_message(self):
        good = dict(message_id=3, chat=dict(type="private", id=_ID))
        for change in (dict(message_id=0), dict(message_id=True), dict(message_id=None),
                       dict(chat=dict(type="group", id=_ID)), dict(chat=dict(type="private", id=42)),
                       dict(chat=dict(type="private", id=float(_ID))), dict(chat=None)):
            self.respond(dict(good, **change))
            self.expect_error(bot.send, _CONFIG, _TEXT)

    def test_redirects_webhook_errors_and_forbidden_never_followed(self):
        for status in (301, 302, 307, 308, 401, 403, 404, 409, 429, 500):
            self.respond(status=status, raw=_TOKEN.encode())
            error = self.expect_error(bot.discover, _TOKEN, _CODE)
            if status == 409:
                self.assertIn("webhook", error)
            self.reply.read.assert_not_called()
        self.assertEqual(self.connect.call_count, 10)
        self.assertEqual(self.conn.close.call_count, 10)

    def test_invalid_response_or_untrusted_error_text(self):
        for raw in (b"{}", b"null", b"\xff", b'{"ok":1}', b'{"ok":false,"ok":true}',
                    b'{"ok":true,"result":[],"result":[]}',
                    json.dumps({"ok": False, "error_code": 409, "description": _TOKEN}).encode()):
            self.respond(raw=raw)
            self.expect_error(bot.discover, _TOKEN, _CODE)
        self.respond(raw=b" " * (1 << 17))
        self.expect_error(bot.send, _CONFIG, _TEXT)
        self.reply.read.assert_called_once_with((64 << 10) + 1)

    def test_no_retry_and_no_secret_in_transport_failures(self):
        for error in (TimeoutError(_TEXT), OSError(_TOKEN), bot.http.client.BadStatusLine(_TOKEN)):
            self.conn.getresponse.side_effect = error
            self.expect_error(bot.send, _CONFIG, _TEXT)
        self.assertEqual(self.conn.request.call_count, 3)
        self.assertEqual(self.conn.close.call_count, 3)
