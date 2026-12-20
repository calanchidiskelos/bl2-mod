"""Desktop access to Basta Uno."""
import game_install
from gate_rules import Settings
import mod_config
from offline_component import Status


def read_settings() -> Settings:
    return mod_config.read("gate", Settings)


def save_settings(choice: Settings) -> None:
    mod_config.write("gate", choice)


def package() -> bytes:
    return game_install.package("gate")


def prepare(folder) -> str:
    return game_install.prepare("gate", folder)


def inspect(steam) -> Status:
    return game_install.inspect("gate", steam)
