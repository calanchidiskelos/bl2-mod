"""Settings shared between the panel and the optional common-enemy mod."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    enabled: bool = False
    multiplier: int = 2
    randomize: bool = False

    def __post_init__(self):
        if (type(self.multiplier) is not int or self.multiplier not in (1, 2, 3)
                or type(self.enabled) is not bool or type(self.randomize) is not bool):
            raise ValueError("Moltiplicatore o opzioni dei nemici non validi")
