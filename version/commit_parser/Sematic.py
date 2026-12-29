import logging
import re
from collections.abc import Generator
from itertools import pairwise

from git import Git, exc

from version.commit_parser.ICommitParser import ICommitParser
from version.commit_parser.models import ParsedCommit, ParsedCommitGroup, ParsedCommitType, ParsedVersion
from version.enums.CommitTypeEnum import CommitTypeEnum
from version.StrictVersion import StrictVersion


class Sematic(ICommitParser):
    log = logging.getLogger(__name__)

    def __init__(self, git: Git, from_version: StrictVersion | None = None, to_version: StrictVersion | None = None) -> None:
        self.git = git

        self.from_version = from_version
        self.to_version = to_version
        self.regex = re.compile(r"(feat|fix|chore|refactor|docs|style|test)(?:\((\S+?)\):|:)\s+(.+)")

    def get_first_commit_hash(self) -> str:
        return str(self.git.rev_list(["--max-parents=0", "HEAD"]))

    def get_tags(self) -> list[StrictVersion]:
        tags_str = self.git.tag(["--sort=-committerdate"]).splitlines()
        tags = [StrictVersion(tag_str) for tag_str in tags_str]
        tags.sort(reverse=True)
        return tags

    def get_tags_in_range(self, from_version: StrictVersion | None = None, to_version: StrictVersion | None = None) -> list[StrictVersion]:
        return [tag for tag in self.get_tags() if (from_version is None or tag >= from_version) and (to_version is None or tag <= to_version)]

    def get_tags_ranges(self, from_version: StrictVersion | None = None, to_version: StrictVersion | None = None) -> Generator[tuple[str, str], None, None]:
        tags = self.get_tags_in_range(from_version, to_version)

        if not tags:
            # No tags detected, run from first hash to head
            yield self.get_first_commit_hash(), "HEAD"
            return

        if to_version not in tags:
            yield str(tags[0]), "HEAD"

        for newer, older in pairwise(tags):
            yield str(older), str(newer)

        if from_version is None:
            yield self.get_first_commit_hash(), str(tags[-1])

    def get_parsed_versions(self) -> Generator[ParsedVersion, None, None]:
        change_log: dict[str, dict[CommitTypeEnum, dict[str, list[ParsedCommit]]]] = {}

        tags_ranges = self.get_tags_ranges(self.from_version, self.to_version)

        # Ask for the revision and subject without decorations from log.decorate.
        log_format = "--format=%h %s"
        for from_version_str, to_version_str in tags_ranges:
            try:
                log = self.git.log([f"{from_version_str}...{to_version_str}", log_format])
            except exc.GitCommandError as e:
                self.log.warning("Failed to fetch normal commit range, starting from first one: %s", e)
                # we failed with specified from_version, lets check if from version is first commit and if not, lets try again or fail now
                first_commit = self.get_first_commit_hash()
                if first_commit == from_version_str:
                    raise

                log = self.git.log([f"{first_commit}...{to_version_str}", log_format])
            commit_types = change_log.setdefault(to_version_str, {})
            for line in log.splitlines():
                # Git chooses the abbreviation length for each revision.
                revision, _, subject = line.partition(" ")
                match = self.regex.fullmatch(subject)
                if match:
                    kind, group, description = match.groups("")
                    commit_type = CommitTypeEnum(kind)
                else:
                    commit_type, group, description = CommitTypeEnum.CHORE, "Info", subject
                groups = commit_types.setdefault(commit_type, {})
                groups.setdefault(group, []).append(ParsedCommit(revision, description))

        for to_version_str, commit_types in change_log.items():
            parsed_commit_types = []
            for commit_type_enum, groups in commit_types.items():
                parsed_groups = [ParsedCommitGroup(parsed_commits=commits, name=group) for group, commits in groups.items()]
                parsed_commit_types.append(ParsedCommitType(commit_type_enum, parsed_groups))

            yield ParsedVersion(
                version=self.to_version if to_version_str == "HEAD" else StrictVersion(to_version_str),
                parsed_commit_types=parsed_commit_types,
            )
