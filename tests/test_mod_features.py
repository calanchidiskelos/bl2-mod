"""The in-game preset and the standalone catalog must describe the same release."""
import ast
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import independent_session
import mod_features
from ingame import menu, server_mode


class FeatureTests(unittest.TestCase):
    def test_exact_monitor_preset_order_labels_and_payloads(self):
        expected = [
            ("hosting", ("Host permanente", True)),
            ("commands_only", ("Chat solo comandi", True)),
            ("voice_muted", ("Silenzia voce", True)),
            ("fifth", ("Quinto posto", True)),
            ("farm", ("Nemici e bottino", menu._FARM)),
            ("missions", ("Missioni in dialogo", True)),
            ("party_tp", ("Teleport per tutti", True)),
            ("rank50", ("Bonus Grado Duro +100%", True)),
            ("robot", ("Deathtrap", True)),
            ("exit_key", ("Viaggio con E", True)),
        ]
        self.assertEqual(list(server_mode._PLAN.items()), expected)
        self.assertEqual(list(mod_features.server_plan(menu._FARM).items()), expected)
        self.assertIs(server_mode._PLAN["farm"][1], menu._FARM)
        for action, (_, value) in server_mode._PLAN.items():
            if action != "farm":
                self.assertIs(value, True)

    def test_only_runnable_entries_are_advertised_as_commands(self):
        entries = mod_features.features()
        for kind, allowed in (("module", independent_session.MODULES), ("action", independent_session.ACTIONS)):
            self.assertEqual(tuple(row["id"] for row in entries if row["standalone"] == kind), allowed)
        kinds = {row["id"]: row["standalone"] for row in entries}
        for key in ("lobby", "damage"):
            self.assertEqual(kinds[key], "check")
        for key in ("hosting", "chat", "voice", "travel", "party_tp", "rank", "revival", "dialogs"):
            self.assertEqual(kinds[key], "bridge")

    def test_json_entries_are_complete_and_have_unique_ids(self):
        entries = mod_features.features()
        self.assertEqual(json.loads(json.dumps(entries, ensure_ascii=False)), entries)
        self.assertEqual(len({row["id"] for row in entries}), len(entries))
        for row in entries:
            self.assertEqual(set(row), {"id", "label", "standalone", "description"})
            self.assertIn(row["standalone"], {"module", "action", "check", "bridge"})
            self.assertTrue(all(type(value) is str and value.strip() for value in row.values()))
        labels = {row["label"] for row in entries}
        self.assertTrue(all(label in labels for label, _ in server_mode._PLAN.values()))

    def test_callers_cannot_modify_other_plans_or_catalog_entries(self):
        first = mod_features.features()
        first[0]["label"] = "changed"
        self.assertNotEqual(mod_features.features()[0]["label"], "changed")
        payload = object()
        plan = mod_features.server_plan(payload)
        self.assertIs(plan["farm"][1], payload)
        plan.clear()
        self.assertEqual(mod_features.server_plan(menu._FARM), server_mode._PLAN)

    def test_catalog_needs_no_game_runtime_or_native_library(self):
        tree = ast.parse(Path(mod_features.__file__).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertIn(alias.name.split(".")[0], sys.stdlib_module_names)
            elif isinstance(node, ast.ImportFrom):
                self.assertEqual(node.level, 0)
                self.assertIn(node.module.split(".")[0], sys.stdlib_module_names)


if __name__ == "__main__":
    unittest.main()
