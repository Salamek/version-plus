import datetime
import json
import re
from collections.abc import Generator
from pathlib import Path

from git import Git

from version.change_log.IChangeLog import IChangeLog
from version.commit_parser.models import ParsedVersion
from version.enums.CommitTypeEnum import CommitTypeEnum
from version.StrictVersion import StrictVersion


class Debian(IChangeLog):
    def __init__(
        self, git: Git, change_log_file: str, message_types: list[CommitTypeEnum] | None = None, project_name: str | None = None, stability: str | None = None, urgency: str | None = None,
    ) -> None:
        self.last_version_regex = re.compile(
            r"\((?P<major>\d+)\.(?P<minor>\d+)\.(?P<patch>\d+)\)\s+(?P<stability>\S+);\s+urgency=(?P<urgency>\S+)",
            re.MULTILINE,
        )

        self.git = git
        self.change_log_file = change_log_file
        self.message_types = message_types if message_types is not None else [CommitTypeEnum.FEAT, CommitTypeEnum.FIX]
        self.project_name = project_name
        self.stability = stability or "unstable"
        self.urgency = urgency or "medium"
        self.commit_type_names = {
            CommitTypeEnum.CHORE: "",
            CommitTypeEnum.DOCS: "Documentation",
            CommitTypeEnum.FEAT: "Features",
            CommitTypeEnum.FIX: "Fixes",
            CommitTypeEnum.REFACTOR: "Refactoring",
            CommitTypeEnum.STYLE: "Styling",
            CommitTypeEnum.TEST: "Tests",
        }

    def _get_tag_info(self, tag_version: StrictVersion) -> tuple[str, str, datetime.datetime] | None:
        result = self.git.for_each_ref([f"refs/tags/{tag_version!s}", '--format={"taggerdate": "%(taggerdate)", "taggeremail": "%(taggeremail)", "taggername": "%(taggername)"}'])

        if not result:
            return None

        tag_info = json.loads(result)
        taggername = tag_info.get("taggername")
        taggeremail = tag_info.get("taggeremail")
        taggerdate = tag_info.get("taggerdate")
        if not taggername or not taggeremail or not taggerdate:
            return None

        return taggername, taggeremail.replace("<", "").replace(">", ""), datetime.datetime.strptime(taggerdate, "%a %b %d %H:%M:%S %Y %z")

    def get_last_version(self) -> StrictVersion | None:
        try:
            with Path(self.change_log_file).open() as f:
                matches = self.last_version_regex.findall(f.read())
                if not matches:
                    return None
                major, minor, patch, _stability, _urgency = matches[0]

                return StrictVersion(f"{major}.{minor}.{patch}")
        except FileNotFoundError:
            return None

    def _generate_version_block(self, parsed_version: ParsedVersion) -> list[str]:
        rows = [
            f"{self.project_name} ({parsed_version.version}) {self.stability}; urgency={self.urgency}",
            "",
        ]

        rows_content = []
        for parsed_commit_type in parsed_version.parsed_commit_types:
            if parsed_commit_type.commit_type_enum not in self.message_types:
                continue
            rows_content.append(f"  * {self.commit_type_names.get(parsed_commit_type.commit_type_enum, parsed_commit_type.commit_type_enum)}")
            for parsed_commit_group in parsed_commit_type.parsed_commit_groups:
                rows_content.append(f"    * {parsed_commit_group.name}")
                rows_content.extend(f"      * {parsed_commit.revision} {parsed_commit.description}" for parsed_commit in parsed_commit_group.parsed_commits)

        if not rows_content:
            rows.append("  * Nothing worth mentioning")
        else:
            rows.extend(rows_content)

        rows.append("")

        tag_info = self._get_tag_info(parsed_version.version) if parsed_version.version else None
        if tag_info:
            name, email, date = tag_info
        else:
            name = self.git.config(["user.name"])
            email = self.git.config(["user.email"])
            date = datetime.datetime.now(datetime.timezone.utc)

        rows.append(
            " -- {} <{}>  {}".format(name, email, date.strftime("%a, %d %b %Y %H:%M:%S %z")),
        )

        rows.append("")
        rows.append("")

        return rows

    def generate(self, parsed_versions: Generator[ParsedVersion, None, None], return_only: bool = False) -> str:  # noqa: FBT001, FBT002 - positional plugin API
        rows = []
        for parsed_version in parsed_versions:
            rows.extend(self._generate_version_block(parsed_version))

        new_content = "\n".join(rows)

        if not return_only:
            self._prepend(new_content)

        return new_content
