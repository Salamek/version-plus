import re
from collections.abc import Generator
from pathlib import Path

from git import Git

from version.change_log.IChangeLog import IChangeLog
from version.commit_parser.models import ParsedVersion
from version.enums.CommitTypeEnum import CommitTypeEnum
from version.StrictVersion import StrictVersion


class WhatIsNew(IChangeLog):
    def __init__(
        self,
        git: Git,
        change_log_file: str,
        message_types: list[CommitTypeEnum] | None = None,
    ) -> None:
        self.last_version_regex = re.compile(
            r"(?P<major>\d+)\.(?P<minor>\d+)\.(?P<patch>\d+)",
            re.MULTILINE,
        )
        self.git = git
        self.change_log_file = change_log_file
        self.message_types = message_types if message_types is not None else [CommitTypeEnum.FEAT, CommitTypeEnum.FIX]
        self.commit_type_names = {
            CommitTypeEnum.CHORE: "",
            CommitTypeEnum.DOCS: "Documentation",
            CommitTypeEnum.FEAT: "Features",
            CommitTypeEnum.FIX: "Fixes",
            CommitTypeEnum.REFACTOR: "Refactoring",
            CommitTypeEnum.STYLE: "Styling",
            CommitTypeEnum.TEST: "Tests",
        }

    def get_last_version(self) -> StrictVersion | None:
        # We will get last version from changelog
        try:
            with Path(self.change_log_file).open() as f:
                matches = self.last_version_regex.findall(f.read())
                if not matches:
                    return None
                major, minor, patch = matches[0]

                return StrictVersion(f"{major}.{minor}.{patch}")
        except FileNotFoundError:
            return None

    def _generate_version_block(self, parsed_version: ParsedVersion) -> list[str]:
        rows = [
            f"# What is new in version {parsed_version.version} ?",
            "",
        ]
        rows_content = []
        for commit_type in parsed_version.parsed_commit_types:
            if commit_type.commit_type_enum not in self.message_types:
                continue
            rows_content.append(f"  * {self.commit_type_names.get(commit_type.commit_type_enum, commit_type.commit_type_enum)}")
            for parsed_commit_group in commit_type.parsed_commit_groups:
                rows_content.append(f"    * {parsed_commit_group.name}")
                rows_content.extend(f"      * {parsed_commit.revision} {parsed_commit.description}" for parsed_commit in parsed_commit_group.parsed_commits)

        if not rows_content:
            rows.append("  * Nothing worth mentioning :)")
        else:
            rows.extend(rows_content)

        rows.append("")
        rows.append("")

        return rows

    def generate(self, parsed_versions: Generator[ParsedVersion, None, None], return_only: bool = False) -> str:  # noqa: FBT001, FBT002 - positional plugin API
        rows = []
        for parsed_version in parsed_versions:
            rows.extend(self._generate_version_block(parsed_version))

        new_content = "\n".join(rows)

        if not return_only:
            print(new_content)
            self._prepend(new_content)

        return new_content
