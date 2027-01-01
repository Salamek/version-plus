from dataclasses import dataclass


@dataclass(frozen=True)
class DetectedVersion:
    pattern: str
    version: str
