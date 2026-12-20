"""Desktop access to the local loot component."""
import game_install
from loot_rules import Settings
import mod_config
from offline_component import Status


def read_settings() -> Settings:
    return mod_config.read("loot", Settings)


def save_settings(choice: Settings) -> None:
    mod_config.write("loot", choice)


def package() -> bytes:
    return game_install.package("loot")


def prepare(folder) -> str:
    return game_install.prepare("loot", folder)


def inspect(steam) -> Status:
    return game_install.inspect("loot", steam)
