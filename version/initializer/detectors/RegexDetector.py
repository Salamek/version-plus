import re

from version.exception import ConfigurationError
from version.initializer.IDetector import IDetector
from version.initializer.models import DetectedVersion


class RegexDetector(IDetector):
    pattern: str

    def detect(self, contents: str) -> DetectedVersion | None:
        matches = re.finditer(self.pattern, contents, re.MULTILINE)
        first = next(matches, None)
        if first is None:
            return None
        if next(matches, None) is not None:
            msg = "Multiple matches for the generated version rule"
            raise ConfigurationError(msg)
        return DetectedVersion(pattern=self.pattern, version=first.group("version"))
