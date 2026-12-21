"""Replay native events against a private package with no game or SDK imports."""
from collections import namedtuple
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace as Record
import unittest
from unittest.mock import Mock, call, patch
from weakref import ref


Page = namedtuple("Page", "title message buttons")


def load_bridge():
    root = "_bridge_test"
    package = ModuleType(root)
    package.__path__ = []
    package.map_target = Mock(spec=["capture", "match"])
    menu = ModuleType(root + ".menu")
    menu.Page = Page
    version = ModuleType(root + ".version")
    version.VERSION = "test"
    path = Path(__file__).resolve().parents[1] / "app" / "ingame" / "bridge.py"
    spec = spec_from_file_location(root + ".bridge", path)
    module = module_from_spec(spec)
    with patch.dict(sys.modules, {root: package, menu.__name__: menu, version.__name__: version,
                                  spec.name: module}):
        spec.loader.exec_module(module)
    return module


class BridgeTests(unittest.TestCase):
    def setUp(self):
        module = load_bridge()
        self.map = module.map_target
        self.now = 10.
        module.monotonic = lambda: self.now
        self.runtime = Mock()
        self.runtime.request.return_value = True
        self.runtime.drain.return_value = ()
        self.menu = Mock(visible=False, state=None)
        self.menu.refresh.return_value = None
        self.menu.close.side_effect = lambda: setattr(self.menu, "visible", False)
        self.menu.home.side_effect = self.home
        self.menu.select.return_value = Page("Seconda", "", ("Indietro",))
        self.menu.back.return_value = None
        self.log = Mock()
        self.sdk = Mock()
        self.sdk.find_enum.return_value = Record(IE_Pressed=0)
        self.manager = Mock()
        # The native manager owns its dialogs while Bridge keeps weak refs.
        self.dialogs = []
        self.manager.ShowDialog.side_effect = self.new_dialog
        self.pc = Record(GFxUIManager=self.manager, bIsTyping=False,
                         PlayerReplicationInfo=Record(bGFxMenuOpen=0))
        self.sdk.find_object.return_value = Record(GamePlayers=[Record(Actor=self.pc)])
        self.hooks = Mock()
        self.hooks.add_hook.return_value = True
        self.commands = Mock()
        self.commands.has_command.return_value = False
        self.commands.add_command.return_value = True
        self.ui = module.Bridge(self.runtime, self.menu, self.sdk, self.hooks, self.commands,
                                Record(WeakPointer=ref), self.log)
        self.ui.start()
        self.events = {name.split(":")[-1]: handler
                       for (name, phase, ident, handler), _ in self.hooks.add_hook.call_args_list}
        self.movie = Mock()

    def tearDown(self):
        self.ui.shutdown()
        self.log.error.assert_not_called()

    def home(self):
        self.menu.visible = True
        return Page("BL2 Mod", "Una <zona>\n& un’uscita", ("Stato", "Mappa"))

    def new_dialog(self):
        self.dialogs.append(Mock())
        return self.dialogs[-1]

    def fire(self, event, obj=None, **args):
        return self.events[event](obj, Record(**args), None, None)

    def tick(self, *replies):
        self.runtime.drain.return_value = replies
        self.now += .1
        self.fire("PlayerTick")

    def test_f8_opens_once_and_foreign_dialog_events_do_nothing(self):
        self.fire("InputKey", Key="F8", Event=1)
        self.menu.home.assert_not_called()
        blocked = self.fire("InputKey", Key="F8", Event=0)
        self.assertEqual(blocked, (self.hooks.Block, True))
        self.fire("SharedHandleInputKey", ukey="F8", uevent=0)
        self.menu.home.assert_called_once_with()
        dialog = self.ui.dialog()
        dialog.SetText.assert_called_once_with("BL2 Mod", "Una &lt;zona&gt;<br>&amp; un’uscita")
        self.assertEqual(dialog.AppendButton.call_count, 2)
        self.now += .5
        foreign = Mock(CurrentSelection=0)
        self.assertIsNone(self.fire("HandleInputKey", foreign, ukey="F8", uevent=0))
        self.fire("Accepted", foreign)
        self.fire("Cancelled", foreign)
        self.tick()
        self.assertIs(self.ui.dialog(), dialog)
        self.menu.select.assert_not_called()
        self.menu.back.assert_not_called()
        self.runtime.request.assert_not_called()
        self.fire("HandleInputKey", dialog, ukey="F8", uevent=0)
        dialog.Close.assert_called_once_with()
        self.assertIsNone(self.ui.dialog)

    def test_transition_waits_for_tick_and_ignores_duplicate_callback(self):
        self.fire("SharedHandleInputKey", ukey="F8", uevent=0)
        first = self.ui.dialog()
        first.CurrentSelection = 1
        self.fire("Accepted", first)
        self.fire("Cancelled", first)
        self.menu.select.assert_not_called()
        self.manager.ShowDialog.assert_called_once_with()
        self.tick()
        self.menu.select.assert_called_once_with(1)
        second = self.ui.dialog()
        self.assertIsNot(first, second)
        self.fire("Cancelled", second)
        self.menu.back.assert_not_called()
        self.tick()
        self.menu.back.assert_called_once_with()
        self.assertIsNone(self.ui.dialog)

    def test_worker_updates_visible_page_on_tick_only(self):
        self.fire("InputKey", Key="F8", Event=0)
        first = self.ui.dialog()
        self.menu.refresh.return_value = Page("Stato", "Host", ("Chiudi",))
        reply = Record(action="status", message="Host")
        self.tick(reply)
        self.menu.refresh.assert_called_once_with(reply)
        first.Close.assert_called_once_with()
        self.ui.dialog().SetText.assert_called_once_with("Stato", "Host")
        self.runtime.request.assert_not_called()

    def test_exit_assist_requires_opt_in_and_does_not_consume_e(self):
        self.fire("InputKey", Key="E", Event=0)
        self.menu.state = Record(exit_key=False, role="host")
        self.fire("InputKey", Key="E", Event=0)
        self.menu.state.exit_key = True
        self.fire("InputKey", Key="E", Event=1)
        self.runtime.request.assert_not_called()
        self.assertIsNone(self.fire("InputKey", Key="E", Event=0))
        self.fire("InputKey", Key="F8", Event=0)
        self.fire("InputKey", Key="E", Event=0)
        self.runtime.request.assert_called_once_with("assist_exit")

    def test_exit_assist_ignores_chat_guests_open_menus_and_missing_state(self):
        self.menu.state = Record(exit_key=True, role="guest")
        self.fire("InputKey", Key="E", Event=0)
        self.menu.state.role = "host"
        self.pc.bIsTyping = True
        self.fire("InputKey", Key="E", Event=0)
        self.pc.bIsTyping = False
        self.pc.PlayerReplicationInfo.bGFxMenuOpen = 1
        self.fire("InputKey", Key="E", Event=0)
        self.pc.PlayerReplicationInfo.bGFxMenuOpen = 0
        del self.pc.bIsTyping
        self.fire("InputKey", Key="E", Event=0)
        self.pc.bIsTyping = False
        self.pc.PlayerReplicationInfo = None
        self.fire("InputKey", Key="E", Event=0)
        self.runtime.request.assert_not_called()

    def test_chat_and_typing_do_not_trigger_map_shortcut_or_console(self):
        for key in "TBL2 FARM ON":
            self.fire("InputKey", Key=key, Event=0)
        self.fire("HandleMapInputKey", self.movie, ukey="T", uevent=1)
        self.pc.bIsTyping = True
        self.assertIsNone(self.fire("HandleMapInputKey", self.movie, ukey="T", uevent=0))
        self.pc.bIsTyping = False
        self.tick()
        self.map.capture.assert_not_called()
        self.menu.command.assert_not_called()
        self.runtime.request.assert_not_called()
        name, command = self.commands.add_command.call_args.args
        self.assertEqual(name, "bl2")
        for invalid in ("bl2 farm on\n", "bl2 " + "x"*40, "bl2 è", "say bl2 farm on"):
            command(invalid, 3)
            self.tick()
        self.menu.command.assert_not_called()
        self.menu.command.return_value = Page("Stato", "", ("Indietro",))
        command("bl2 stato", 3)
        self.menu.command.assert_not_called()
        self.tick()
        self.menu.command.assert_called_once_with("bl2 stato")
        self.runtime.request.assert_not_called()

    def map_key(self):
        self.map.capture.return_value = "rombo"
        self.point = Record(allowed=True, label="Sir Hammerlock", distance=250)
        self.map.match.return_value = self.point
        blocked = self.fire("HandleMapInputKey", self.movie, ukey="T", uevent=0)
        self.assertEqual(blocked, (self.hooks.Block, True))
        self.runtime.request.assert_called_once_with("travel")
        self.manager.ShowDialog.assert_not_called()
        return Record(action="travel", ok=True, travel=object(), message="OK")

    def preview(self):
        reply = self.map_key()
        self.tick(reply)
        self.map.match.assert_called_once_with("rombo", reply.travel)
        dialog = self.ui.dialog()
        options = [args for args, _ in dialog.AppendButton.call_args_list]
        self.assertEqual([opt[1] for opt in options], ["Annulla", "Teletrasportami"])
        dialog.SetDefaultButton.assert_called_once_with(options[0][0], True)
        return dialog

    def test_map_confirmation_recaptures_selection_and_preserves_exact_point(self):
        dialog = self.preview()
        dialog.CurrentSelection = 1
        self.fire("Accepted", dialog)
        self.runtime.request.assert_called_once_with("travel")
        self.tick()
        self.assertEqual(self.map.capture.call_args_list, [call(self.movie)] * 3)
        self.assertEqual(self.runtime.request.call_args_list, [call("travel"), call("jump", self.point)])
        self.assertIs(self.runtime.request.call_args.args[1], self.point)
        self.assertIsNone(self.ui.target)
        self.assertIsNone(self.ui.destination)

    def test_escape_from_preview_does_not_jump(self):
        self.fire("Cancelled", self.preview())
        self.tick()
        self.runtime.request.assert_called_once_with("travel")
        self.assertIsNone(self.ui.target)

    def test_default_button_does_not_jump(self):
        dialog = self.preview()
        dialog.CurrentSelection = 0
        self.fire("Accepted", dialog)
        self.tick()
        self.runtime.request.assert_called_once_with("travel")

    def test_changed_marker_before_results_dismisses_preview(self):
        reply = self.map_key()
        self.map.capture.return_value = "uscita"
        self.tick(reply)
        self.manager.ShowDialog.assert_not_called()
        self.map.match.assert_not_called()
        self.assertIsNone(self.ui.target)

    def test_changed_marker_after_confirmation_blocks_jump(self):
        dialog = self.preview()
        dialog.CurrentSelection = 1
        self.fire("Accepted", dialog)
        self.map.capture.return_value = None
        self.tick()
        self.runtime.request.assert_called_once_with("travel")
        self.assertIsNone(self.ui.target)

    def test_expired_preview_blocks_jump(self):
        dialog = self.preview()
        self.now += 16.
        dialog.CurrentSelection = 1
        self.fire("Accepted", dialog)
        self.tick()
        self.runtime.request.assert_called_once_with("travel")

    def test_rejected_destination_only_offers_close(self):
        reply = self.map_key()
        self.point.allowed = False
        self.tick(reply)
        dialog = self.ui.dialog()
        self.assertEqual(dialog.AppendButton.call_count, 1)
        self.assertEqual(dialog.AppendButton.call_args.args[1], "Chiudi")
        self.assertIsNone(self.ui.target)
        self.runtime.request.assert_called_once_with("travel")

    def test_dialog_unavailable_clears_destination_and_allows_next_t(self):
        reply = self.map_key()
        self.manager.ShowDialog.side_effect = None
        self.manager.ShowDialog.return_value = None
        self.tick(reply)
        self.assertIsNone(self.ui.target)
        self.assertIsNone(self.ui.destination)
        self.assertIsNone(self.ui.dialog)
        self.fire("HandleMapInputKey", self.movie, ukey="T", uevent=0)
        self.assertEqual(self.runtime.request.call_args_list, [call("travel")] * 2)

    def test_missing_button_never_leaves_a_partial_confirmation(self):
        reply = self.map_key()
        dialog = self.new_dialog()
        dialog.AppendButton.side_effect = [True, False]
        self.manager.ShowDialog.side_effect = None
        self.manager.ShowDialog.return_value = dialog
        self.tick(reply)
        dialog.Close.assert_called_once_with()
        dialog.ApplyLayout.assert_not_called()
        self.assertIsNone(self.ui.target)
        self.assertIsNone(self.ui.destination)
        self.assertIsNone(self.ui.dialog)
        dialog.CurrentSelection = 1
        self.fire("Accepted", dialog)
        self.tick()
        self.runtime.request.assert_called_once_with("travel")

    def test_shutdown_unregisters_its_callbacks_once_and_ignores_late_events(self):
        registered = list(self.ui.handlers)
        self.ui.shutdown()
        self.ui.shutdown()
        self.runtime.close.assert_called_once_with(timeout=1.)
        self.commands.remove_command.assert_called_once_with("bl2")
        self.assertEqual(self.hooks.remove_hook.call_args_list,
                         [call(*hook) for hook in reversed(registered)])
        self.fire("InputKey", Key="F8", Event=0)
        self.commands.add_command.call_args.args[1]("bl2 stato", 3)
        self.tick()
        self.menu.home.assert_not_called()
        self.menu.command.assert_not_called()
        self.runtime.request.assert_not_called()
