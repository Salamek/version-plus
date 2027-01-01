import json
import re

from version.exception import ConfigurationError
from version.initializer.IDetector import IDetector
from version.initializer.models import DetectedVersion

_FIELD = r'"version"\s*:\s*"(?P<version>[^"\\]+)"'


class PackageJson(IDetector):
    name = "package-json"

    def detect(self, contents: str) -> DetectedVersion | None:
        """Use JSON at init time only. Prove the generated regex targets the root."""
        try:
            # Keep duplicate keys visible and ignore unrelated integer sizes.
            pairs = json.loads(contents, object_pairs_hook=tuple, parse_int=lambda _: None)
        except (ValueError, RecursionError) as error:
            msg = "Invalid JSON"
            raise ConfigurationError(msg) from error
        if not isinstance(pairs, tuple):
            return None
        versions = [value for key, value in pairs if key == "version"]
        if not versions:
            return None
        if len(versions) != 1 or not isinstance(versions[0], str) or not versions[0]:
            msg = "Expected one non-empty top-level version string"
            raise ConfigurationError(msg)

        version = versions[0]
        for pattern in self._patterns(contents):
            matches = re.finditer(pattern, contents, re.MULTILINE)
            match = next(matches, None)
            if not match or next(matches, None) or match.group("version") != version:
                continue
            # A nested key can have the same value. Blank the capture in memory
            # and check that only a match on the root field can pass.
            start, end = match.span("version")
            probe = contents[:start] + contents[end:]
            if json.loads(probe, parse_int=str)["version"] == "":
                return DetectedVersion(pattern=pattern, version=version)

        msg = "Cannot isolate the top-level version with a single regex. Put it on its own line with distinct indentation"
        raise ConfigurationError(msg)

    @staticmethod
    def _patterns(contents: str) -> list[str]:
        # Prefer a layout-specific rule so later nested keys stay untouched.
        indents = dict.fromkeys(re.findall(r'^([ \t]*)"version"\s*:', contents, re.MULTILINE))
        patterns = ["^" + indent.replace("\t", r"\t") + _FIELD for indent in indents]
        # Compact JSON: only cross simple fields before the first nested object.
        patterns.append(r"\A\s*\{\s*" + _FIELD)
        patterns.append(r"\A\s*\{[^{}\[\]]*?,\s*" + _FIELD)
        return patterns
