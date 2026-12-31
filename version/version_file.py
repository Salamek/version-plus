"""Match configured version files without treating nested JSON keys as versions."""

import json
import re
from pathlib import Path
from typing import NamedTuple

# Keep recognizing the exact rule written by previous versions of 'version init'.
PACKAGE_JSON_REGEXP = r"['\"]version['\"]\s*:\s*['\"](?P<version>[^'\"]+)['\"]"
_OBJECT_START = re.compile(r"\ufeff?[ \t\r\n]*\{[ \t\r\n]*")
_COLON = re.compile(r"[ \t\r\n]*:[ \t\r\n]*")
_SEPARATOR = re.compile(r"[ \t\r\n]*([,}])[ \t\r\n]*")


class PackageVersion(NamedTuple):
    value: str
    content: str
    start: int
    end: int

    def replace(self, version: str) -> str:
        return self.content[: self.start] + json.dumps(version) + self.content[self.end :]


def _package_version(content: str) -> PackageVersion | None:
    """Decode whole member values, keeping the source span of the top-level version."""
    opening = _OBJECT_START.match(content)
    if not opening:
        return None

    # Only strings matter here. Skip integer conversion and its digit limit.
    decoder = json.JSONDecoder(parse_int=lambda _: None)
    pos = opening.end()
    result = None
    try:
        while content.startswith('"', pos):
            key, end = decoder.raw_decode(content, pos)
            colon = _COLON.match(content, end)
            if not colon:
                return None
            value, end = decoder.raw_decode(content, colon.end())
            if key == "version":
                if result or not isinstance(value, str) or not value:
                    return None
                result = PackageVersion(value, content, colon.end(), end)

            separator = _SEPARATOR.match(content, end)
            if not separator:
                return None
            pos = separator.end()
            if separator[1] == "}":
                return result if pos == len(content) else None
    except (ValueError, RecursionError):
        return None
    return None


def match_version_file(path: Path, name: str, regexp: re.Pattern[str], *, encoding: str | None = None) -> re.Match[str] | PackageVersion | None:
    if path.name == "package.json" and name == "package-json" and regexp.pattern == PACKAGE_JSON_REGEXP:
        # Avoid universal newline translation when replacing just the JSON string.
        return _package_version(path.read_bytes().decode("utf-8"))
    return regexp.search(path.read_text(encoding=encoding))
