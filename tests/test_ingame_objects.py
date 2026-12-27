"""Game object services never resolve on a worker or after shutdown."""
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from ingame import objects


class GameObjectsTests(unittest.TestCase):
    def setUp(self):
        self.calls = dict(find_object=("kind", "path"), find_enum=("name",), find_class=("class",),
                          construct_object=("kind", "owner"), make_struct=("Color",), weak=(object(),))
        self.ops = {name: Mock() for name in self.calls}
        self.api = objects.GameObjects(**self.ops)

    def test_only_complete_services_accepted(self):
        for name in self.calls:
            with self.subTest(name=name), self.assertRaises(TypeError):
                objects.GameObjects(**dict(self.ops, **{name: None}))

    def test_forward_only_on_owner_and_release_all_services(self):
        with patch.object(objects, "get_ident", return_value=-1):
            for name, args in self.calls.items():
                with self.assertRaises(RuntimeError):
                    getattr(self.api, name)(*args)
            with self.assertRaises(RuntimeError):
                self.api.close()
        for name, args in self.calls.items():
            self.assertIs(getattr(self.api, name)(*args),self.ops[name].return_value)
        self.api.close()
        self.api.close()
        for name, args in self.calls.items():
            with self.assertRaises(RuntimeError):
                getattr(self.api, name)(*args)
            self.ops[name].assert_called_once_with(*args)
