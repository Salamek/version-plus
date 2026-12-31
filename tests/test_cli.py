import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from git import Repo

from version import __version__
from version.exception import ConfigurationError, ProjectVersionError
from version.initializer import initialize_project
from version.StrictVersion import StrictVersion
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

    assert version.get_project_dir() == project_dir
    assert version.get_config_file() == project_dir / ".version.yml"


@pytest.mark.parametrize(
    ("generator", "filename", "header"),
    [
        ("WhatIsNew", "NEWS.md", "# What is new in version 1.2.3 ?"),
        ("Debian", "debian/changelog", "example (1.2.3) unstable; urgency=medium"),
    ],
)
def test_release_uses_selected_projects_changelog(tmp_path: Path, generator: str, filename: str, header: str) -> None:
    project = tmp_path / "project"
    repo = Repo.init(project)
    with repo.config_writer() as config:
        config.set_value("user", "name", "Version Test")
        config.set_value("user", "email", "test@example.org")
        config.set_value("core", "abbrev", 7)
    arguments = {"project_name": "example"} if generator == "Debian" else {}
    settings = {
        "GIT": {"AUTO_PUSH": False, "COMMIT_PARSER": "version.commit_parser.Sematic"},
        "REGEXPS": {"full": "(?P<version>.+)"},
        "VERSION_FILES": {"VERSION": "full"},
        "CHANGE_LOGS": {filename: {"generator": f"version.change_log.{generator}", "arguments": arguments}},
    }
    (project / ".version.yml").write_text(yaml.safe_dump(settings), encoding="utf-8")
    (project / "VERSION").write_text("1.2.3\n", encoding="utf-8")
    news = project / filename
    news.parent.mkdir(exist_ok=True)
    previous = f"{header}\nPrevious release\n"
    news.write_text(previous, encoding="utf-8")
    repo.index.add([".version.yml", "VERSION", filename])
    repo.index.commit("Initial release")
    repo.create_tag("1.2.3")
    repo.index.commit("feat: Export reports")

    caller_news = tmp_path / filename
    caller_news.parent.mkdir(exist_ok=True)
    original = b"Unrelated notes"
    caller_news.write_bytes(original)

    args = ("+", "-p", "project")
    preview = run_cli(tmp_path, *args, "--dry")
    assert preview.returncode == 0, preview.stdout + preview.stderr
    assert "Export reports" in preview.stdout
    assert header not in preview.stdout
    assert news.read_text(encoding="utf-8") == previous
    assert caller_news.read_bytes() == original

    result = run_cli(tmp_path, *args, "--all_yes")
    assert result.returncode == 0, result.stdout + result.stderr
    assert caller_news.read_bytes() == original
    content = news.read_text(encoding="utf-8")
    assert "1.2.4" in content
    assert "Export reports" in content
    assert content.count(header) == 1
    assert content.endswith(previous)
    assert (repo.commit("1.2.4").tree / filename).data_stream.read() == news.read_bytes()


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


@pytest.mark.parametrize("change", ["unstaged", "staged", "staged-and-reverted"])
def test_release_leaves_uncommitted_changes_alone(tmp_path: Path, change: str) -> None:
    repo = Repo.init(tmp_path)
    with repo.config_writer() as config:
        config.set_value("user", "name", "Version Test")
        config.set_value("user", "email", "test@example.org")
    (tmp_path / ".version.yml").write_text(
        "GIT:\n  AUTO_PUSH: false\nREGEXPS:\n  full: '(?P<version>.+)'\nVERSION_FILES:\n  VERSION: full\n",
        encoding="utf-8",
    )
    version_file = tmp_path / "VERSION"
    version_file.write_text("1.2.3", encoding="utf-8")
    notes = tmp_path / "notes.txt"
    notes.write_text("original", encoding="utf-8")
    repo.index.add([".version.yml", "VERSION", "notes.txt"])
    initial = repo.index.commit("Initial release")

    notes.write_text("work in progress", encoding="utf-8")
    if change != "unstaged":
        repo.index.add(["notes.txt"])
    if change == "staged-and-reverted":
        notes.write_text("original", encoding="utf-8")
    staged = repo.git.diff("--cached")
    unstaged = repo.git.diff()

    result = run_cli(tmp_path, "+", "--all_yes")

    assert "There are uncommitted changes" in result.stdout
    assert "notes.txt" in result.stdout
    assert repo.head.commit == initial
    assert not list(repo.tags)
    assert version_file.read_text(encoding="utf-8") == "1.2.3"
    assert repo.git.diff("--cached") == staged
    assert repo.git.diff() == unstaged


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


@pytest.mark.parametrize("existing_tag", [False, True])
def test_auto_push_without_auto_tag_only_pushes_the_branch(tmp_path: Path, *, existing_tag: bool) -> None:
    project = tmp_path / "project"
    repo = Repo.init(project)
    with repo.config_writer() as config:
        config.set_value("user", "name", "Version Test")
        config.set_value("user", "email", "test@example.org")
        config.set_value("push", "default", "current")
    remote = Repo.init(tmp_path / "remote.git", bare=True)
    repo.create_remote("origin", str(tmp_path / "remote.git"))
    (project / ".version.yml").write_text(
        "GIT:\n  AUTO_TAG: false\n  AUTO_PUSH: true\nREGEXPS:\n  full: '(?P<version>.+)'\nVERSION_FILES:\n  VERSION: full\n",
        encoding="utf-8",
    )
    (project / "VERSION").write_text("1.2.3", encoding="utf-8")
    repo.index.add([".version.yml", "VERSION"])
    initial = repo.index.commit("Initial release")
    if existing_tag:
        repo.create_tag("1.2.4")

    result = run_cli(project, "+", "--all_yes")

    assert result.returncode == 0, result.stdout + result.stderr
    assert repo.head.commit != initial
    assert remote.commit(repo.active_branch.name) == repo.head.commit
    assert not remote.tags
    if existing_tag:
        assert repo.commit("1.2.4") == initial
    else:
        assert not repo.tags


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


@pytest.mark.parametrize(
    ("template", "current"),
    [
        ('{"version":"@","scripts":{"version":"echo original"},"dependencies":{"version":"^0.1.0"}}', "1.2.3"),
        ('{"scripts":{"version":"echo original"},"other":[{"version":"1.2.3"}],"version":"@"}\n', "1.2.3"),
        ('{\r\n\t"dependencies": {"version": "9.9.9"},\r\n\t"version" : "@"\r\n}\r\n', "1.2.3"),
        pytest.param('{"version":"@","other":' + "9" * 4301 + "}", "1.2.3", id="large-integer"),
        (r'{"note":"a \"version\": \"2.0\" } \\","ver\u0073ion":"@","scripts":{"version":"echo {x}"}}', r"1\u002e2.3"),
    ],
)
def test_package_version_preserves_other_fields_and_formatting(tmp_path: Path, template: str, current: str) -> None:
    manifest = template.replace("@", current)
    Repo.init(tmp_path)
    package = tmp_path / "package.json"
    package.write_bytes(manifest.encode())
    (tmp_path / "pyproject.toml").write_text('version = "1.2.3"\n', encoding="utf-8")
    options = make_options(tmp_path, "+")
    initialize_project(options)

    version = Version(options)
    assert version.get_config()["VERSION_FILES"]["package.json"] == "package-json"
    assert str(version.find_version()) == "1.2.3"
    new = StrictVersion("1.2.4")
    assert version.mark_version_files(new, dry=True) == []
    assert package.read_bytes() == manifest.encode()
    assert package in version.mark_version_files(new)
    assert package.read_bytes() == template.replace("@", "1.2.4").encode()
    assert version.find_version() == new


@pytest.mark.parametrize(
    "manifest",
    [
        '{"scripts":{"version":"echo original"}}',
        '{"version":null,"dependencies":{"version":"1.2.3"}}',
        '{"version":123,"scripts":{"version":"1.2.3"}}',
        '[{"version":"1.2.3"}]',
        '{"version":"1.2.3",',
    ],
)
def test_package_requires_top_level_version_string(tmp_path: Path, manifest: str) -> None:
    Repo.init(tmp_path)
    package = tmp_path / "package.json"
    package.write_text(manifest, encoding="utf-8")
    options = make_options(tmp_path, "+")
    with pytest.raises(ConfigurationError, match="No version strings found"):
        initialize_project(options)
    assert not (tmp_path / ".version.yml").exists()

    package.write_text('{"version":"1.2.3"}', encoding="utf-8")
    initialize_project(options)
    package.write_text(manifest, encoding="utf-8")
    version = Version(options)
    with pytest.raises(ProjectVersionError, match="No version files found"):
        version.find_version()
    assert version.mark_version_files(StrictVersion("1.2.4")) == []
    assert package.read_text(encoding="utf-8") == manifest


def test_existing_package_config_respects_custom_regexp(tmp_path: Path) -> None:
    Repo.init(tmp_path)
    package = tmp_path / "package.json"
    package.write_text('{"dependencies":{"version":"9.9.9"},"version":"1.2.3","build":"2.0.0"}', encoding="utf-8")
    config = tmp_path / ".version.yml"
    options = make_options(tmp_path, "+")
    original = r"['\"]version['\"]\s*:\s*['\"](?P<version>[^'\"]+)['\"]"
    custom = r'"build":"(?P<version>[^"]+)"'
    for pattern, current, new in [(original, "1.2.3", "1.2.4"), (custom, "2.0.0", "2.0.1")]:
        settings = {"REGEXPS": {"package-json": pattern}, "VERSION_FILES": {"package.json": "package-json"}}
        config.write_text(yaml.safe_dump(settings), encoding="utf-8")
        version = Version(options)
        assert str(version.find_version()) == current
        version.mark_version_files(StrictVersion(new))
    assert package.read_text(encoding="utf-8") == '{"dependencies":{"version":"9.9.9"},"version":"1.2.4","build":"2.0.1"}'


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


def test_changelog_dry_run_previews_without_writing(tmp_path: Path) -> None:
    config = """\
GIT:
  COMMIT_PARSER: version.commit_parser.Sematic
  AUTO_PUSH: false
REGEXPS:
  python: '__version__ = "(?P<version>[^"]+)"'
VERSION_FILES:
  sample.py: python
CHANGE_LOGS:
  NEWS.md:
    generator: version.change_log.WhatIsNew
  debian/changelog:
    generator: version.change_log.Debian
    arguments:
      project_name: example
"""
    (tmp_path / ".version.yml").write_text(config, encoding="utf-8")
    news = tmp_path / "NEWS.md"
    original = b"Previous release\n"
    news.write_bytes(original)
    debian = tmp_path / "debian" / "changelog"

    with Repo.init(tmp_path) as repo:
        with repo.config_writer() as writer:
            writer.set_value("user", "name", "Test Author")
            writer.set_value("user", "email", "author@example.com")
            writer.set_value("core", "abbrev", 12)
        for tag, message in [("1.2.3", "Initial release"), ("1.3.0", "feat: Export reports")]:
            (tmp_path / "sample.py").write_text(f'__version__ = "{tag}"\n', encoding="utf-8")
            repo.index.add(["sample.py"])
            repo.index.commit(message)
            repo.create_tag(tag)

    args = ("changelog", "generate", "1.2.3", "1.3.0")
    preview = run_cli(tmp_path, *args, "--dry")

    assert preview.returncode == 0, preview.stdout + preview.stderr
    assert news.read_bytes() == original
    assert not debian.parent.exists()
    assert preview.stdout.count("# What is new in version 1.3.0 ?") == 1
    assert preview.stdout.count("example (1.3.0)") == 1
    assert preview.stdout.count("Export reports") == 2  # Once per generator.

    result = run_cli(tmp_path, *args)
    assert result.returncode == 0, result.stdout + result.stderr
    new_content = news.read_text(encoding="utf-8")
    assert "Export reports" in new_content
    assert new_content.endswith("Previous release\n")
    assert "Export reports" in debian.read_text(encoding="utf-8")
