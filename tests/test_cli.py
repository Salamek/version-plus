import os
import subprocess
import sys
from pathlib import Path

import yaml
from git import Repo

from version import __version__
from version.Version import Version


def make_options(project_dir: Path, version: str, *, dry: bool = False) -> dict[str, object]:
    return {
        "--all_yes": False,
        "--config_file": None,
        "--dry": dry,
        "--force": False,
        "--project_dir": str(project_dir),
        "<version>": version,
    }


def test_version_option_prints_package_version(tmp_path: Path) -> None:
    environment = os.environ.copy()
    environment["PYTHONPATH"] = str(Path(__file__).parent.parent)
    result = subprocess.run(
        [sys.executable, "-m", "version", "--version"],
        cwd=tmp_path,
        env=environment,
        check=True,
        capture_output=True,
        text=True,
    )

    assert result.stdout.strip() == __version__


def test_project_dir_resolves_to_selected_directory(tmp_path: Path) -> None:
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    Repo.init(project_dir)
    (project_dir / ".version.yml").write_text(
        'REGEXPS:\n  python: \'__version__ = \\"(?P<version>[^\\"]+)\\"\'\nVERSION_FILES:\n  version.py: python\n',
        encoding="utf-8",
    )
    (project_dir / "version.py").write_text('__version__ = "1.2.3"\n', encoding="utf-8")

    version = Version(make_options(project_dir, "+"))

    assert Path(version.get_project_dir()) == project_dir


def test_dry_run_is_non_interactive_and_does_not_modify_files(tmp_path: Path) -> None:
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    Repo.init(project_dir)
    config = """\
GIT:
  AUTO_COMMIT: true
  AUTO_TAG: true
  AUTO_PUSH: false
REGEXPS:
  python: '__version__ = "(?P<version>[^"]+)"'
VERSION_FILES:
  version.py: python
"""
    (project_dir / ".version.yml").write_text(config, encoding="utf-8")
    version_file = project_dir / "version.py"
    original = '__version__ = "1.2.3"\n'
    version_file.write_text(original, encoding="utf-8")

    Version(make_options(project_dir, "++", dry=True)).mark()

    assert version_file.read_text(encoding="utf-8") == original
    assert not list(Repo(project_dir).tags)


def test_release_updates_files_changelog_and_local_remote(tmp_path: Path) -> None:
    project = tmp_path / "project"
    repo = Repo.init(project)
    with repo.config_writer() as config:
        config.set_value("user", "name", "Version Test")
        config.set_value("user", "email", "test@example.org")
        config.set_value("core", "abbrev", 7)
        config.set_value("push", "default", "current")
    remote = Repo.init(tmp_path / "remote.git", bare=True)
    repo.create_remote("releases", str(tmp_path / "remote.git"))

    (project / ".version.yml").write_text(
        r"""GIT:
  AUTO_PUSH: releases
  COMMIT_PARSER: version.commit_parser.Sematic
REGEXPS:
  parts: 'v1: (?P<major>\d+)\.(?P<minor>\d+)\.(?P<patch>\d+)'
  full: 'pkgver=(?P<version>.+)'
VERSION_FILES:
  '**/version.txt': parts
  PKGBUILD: full
CHANGE_LOGS:
  docs/changes.md:
    generator: version.change_log.WhatIsNew
""",
        encoding="utf-8",
    )
    module = project / "module"
    module.mkdir()
    parts = module / "version.txt"
    parts.write_text("v1: 1.2.3\n", encoding="utf-8")
    package = project / "PKGBUILD"
    package.write_text("pkgver=1.2.3\n", encoding="utf-8")
    repo.index.add([".version.yml", "module/version.txt", "PKGBUILD"])
    repo.index.commit("Initial release")
    repo.create_tag("1.2.3")
    repo.index.commit("feat(cli): preview a release")

    preview = run_cli(project, "+++", "--dry")
    assert preview.returncode == 0, preview.stdout + preview.stderr
    assert "preview a release" in preview.stdout
    assert not (project / "docs").exists()
    assert not remote.refs

    result = run_cli(project, "+++", "--all_yes")
    assert result.returncode == 0, result.stdout + result.stderr
    assert parts.read_text(encoding="utf-8") == "v1: 2.0.0\n"
    assert package.read_text(encoding="utf-8") == "pkgver=2.0.0\n"
    assert "preview a release" in (project / "docs/changes.md").read_text(encoding="utf-8")
    assert not repo.is_dirty(untracked_files=True)
    assert repo.head.commit.message == "New version 2.0.0"
    assert remote.commit("2.0.0") == repo.head.commit
    assert remote.commit(repo.active_branch.name) == repo.head.commit


def run_cli(project_dir: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    environment = os.environ.copy()
    environment["PYTHONPATH"] = str(Path(__file__).parent.parent)
    return subprocess.run(  # noqa: S603 - fixed interpreter and module, test arguments only
        [sys.executable, "-m", "version", *arguments],
        cwd=project_dir,
        check=False,
        env=environment,
        capture_output=True,
        text=True,
    )


def test_init_detects_common_version_files(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "example"\nversion = "1.2.3"\n',
        encoding="utf-8",
    )
    package_dir = tmp_path / "example"
    package_dir.mkdir()
    (package_dir / "__init__.py").write_text('__version__ = "1.2.3"\n', encoding="utf-8")

    result = run_cli(tmp_path, "init")

    assert result.returncode == 0, result.stdout + result.stderr
    config = yaml.safe_load((tmp_path / ".version.yml").read_text(encoding="utf-8"))
    assert config["GIT"]["AUTO_COMMIT"] is True
    assert config["GIT"]["AUTO_TAG"] is True
    assert config["GIT"]["AUTO_PUSH"] is False
    assert config["VERSION_FILES"] == {
        "pyproject.toml": "toml",
        "example/__init__.py": "python",
    }


def test_init_ignores_version_console_script(tmp_path: Path) -> None:
    Repo.init(tmp_path)
    metadata = tmp_path / "pyproject.toml"
    original = """\
[project]
name = "example"
dynamic = ["version"]

[project.scripts]
version = "example.__main__:main"

[tool.setuptools.dynamic]
version = {attr = "example.__version__"}
"""
    metadata.write_text(original, encoding="utf-8")
    package = tmp_path / "example"
    package.mkdir()
    module = package / "__init__.py"
    module.write_text('__version__ = "1.2.3"\n', encoding="utf-8")

    result = run_cli(tmp_path, "init")
    assert result.returncode == 0, result.stdout + result.stderr
    version = Version(make_options(tmp_path, "++"))
    assert version.get_config()["VERSION_FILES"] == {"example/__init__.py": "python"}
    version.mark_version_files(version.find_version().advance_minor())
    assert module.read_text(encoding="utf-8") == '__version__ = "1.3.0"\n'
    assert metadata.read_text(encoding="utf-8") == original


def test_init_does_not_overwrite_configuration_without_force(tmp_path: Path) -> None:
    config_path = tmp_path / ".version.yml"
    config_path.write_text("keep: me\n", encoding="utf-8")
    (tmp_path / "package.json").write_text('{"version": "1.2.3"}\n', encoding="utf-8")

    result = run_cli(tmp_path, "init")

    assert result.returncode == 1
    assert "already exists" in result.stdout
    assert config_path.read_text(encoding="utf-8") == "keep: me\n"


def test_init_refuses_different_versions(tmp_path: Path) -> None:
    (tmp_path / "package.json").write_text('{"version": "1.2.3"}\n', encoding="utf-8")
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "example"\nversion = "2.0.0"\n',
        encoding="utf-8",
    )

    result = run_cli(tmp_path, "init")

    assert result.returncode == 1
    assert "different versions" in result.stdout
    assert not (tmp_path / ".version.yml").exists()


def test_status_outside_git_repository_has_friendly_error(tmp_path: Path) -> None:
    (tmp_path / ".version.yml").write_text(
        'REGEXPS:\n  python: \'__version__ = "(?P<version>[^"]+)"\'\nVERSION_FILES:\n  sample.py: python\n',
        encoding="utf-8",
    )
    (tmp_path / "sample.py").write_text('__version__ = "1.2.3"\n', encoding="utf-8")

    result = run_cli(tmp_path, "status")

    assert result.returncode == 1
    assert "not a Git repository" in result.stdout
    assert "Traceback" not in result.stderr
