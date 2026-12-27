from dataclasses import dataclass

from version.enums.CommitTypeEnum import CommitTypeEnum
from version.StrictVersion import StrictVersion


@dataclass
class ParsedCommit:
    revision: str
    description: str


@dataclass
class ParsedCommitGroup:
    parsed_commits: list[ParsedCommit]
    name: str | None = None


@dataclass
class ParsedCommitType:
    commit_type_enum: CommitTypeEnum
    parsed_commit_groups: list[ParsedCommitGroup]


@dataclass
class ParsedVersion:
    version: StrictVersion | None
    parsed_commit_types: list[ParsedCommitType]
