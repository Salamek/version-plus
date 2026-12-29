from pathlib import Path

import pytest
from git import Repo

from version.commit_parser.models import ParsedCommit
from version.commit_parser.Sematic import Sematic
from version.enums.CommitTypeEnum import CommitTypeEnum
from version.StrictVersion import StrictVersion


@pytest.mark.parametrize(("abbrev", "decorate"), [(7, "no"), (12, "no"), (7, "full")])
def test_parse_commits_with_custom_log_settings(tmp_path: Path, abbrev: int, decorate: str) -> None:
    with Repo.init(tmp_path) as repo:
        with repo.config_writer() as writer:
            writer.set_value("user", "name", "Version Test")
            writer.set_value("user", "email", "author@example.com")
            writer.set_value("core", "abbrev", abbrev)
            writer.set_value("log", "decorate", decorate)

        repo.index.commit("Initial release")
        repo.create_tag("1.0.0")
        feature = repo.index.commit("feat(cli): Export reports")
        other = repo.index.commit("Update example output")
        fix = repo.index.commit("fix: Preserve spaces")
        repo.create_tag("1.1.0")
        repo.index.commit("feat: Not released yet")

        parser = Sematic(repo.git, StrictVersion("1.0.0"), StrictVersion("1.1.0"))
        (release,) = parser.get_parsed_versions()

        groups = {
            (kind.commit_type_enum, group.name): group.parsed_commits
            for kind in release.parsed_commit_types
            for group in kind.parsed_commit_groups
        }
        assert groups == {
            (CommitTypeEnum.FEAT, "cli"): [ParsedCommit(repo.git.rev_parse("--short", feature.hexsha), "Export reports")],
            (CommitTypeEnum.FIX, ""): [ParsedCommit(repo.git.rev_parse("--short", fix.hexsha), "Preserve spaces")],
            (CommitTypeEnum.CHORE, "Info"): [ParsedCommit(repo.git.rev_parse("--short", other.hexsha), "Update example output")],
        }
