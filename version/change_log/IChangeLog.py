from collections.abc import Generator
from pathlib import Path

from version.commit_parser.models import ParsedVersion
from version.StrictVersion import StrictVersion


class IChangeLog:
    change_log_file: str

    def _prepend(self, new_content: str) -> None:
        path = Path(self.change_log_file)
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            original_content = path.read_text()
        except FileNotFoundError:
            original_content = ""
        path.write_text(new_content + original_content)

    def get_last_version(self) -> StrictVersion | None:
        raise NotImplementedError

    def generate(self, parsed_versions: Generator[ParsedVersion, None, None], return_only: bool = False) -> str:  # noqa: FBT001, FBT002 - positional plugin API
        raise NotImplementedError
