"""Desktop access to the local enemy component."""
import game_install
from mob_rules import Settings
import mod_config
from offline_component import Status


def read_settings() -> Settings:
    return mod_config.read("mobs", Settings)


def save_settings(choice: Settings) -> None:
    mod_config.write("mobs", choice)


def package() -> bytes:
    return game_install.package("mobs")


def prepare(folder) -> str:
    return game_install.prepare("mobs", folder)


def inspect(steam) -> Status:
    return game_install.inspect("mobs", steam)
