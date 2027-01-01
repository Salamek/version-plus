import re
from pathlib import Path

import pytest
import yaml
from git import Repo

from version.exception import ConfigurationError
from version.initializer import discover_version_files, initialize_project
from version.Version import Version


@pytest.mark.parametrize(
    ("filename", "content", "name"),
    [
        ("__init__.py", '__version__ = "1.2.3"', "python"),
        ("setup.py", "setup(version='1.2.3')", "setup-py"),
        ("pyproject.toml", '[project]\nversion = "1.2.3"', "toml"),
        ("Cargo.toml", '[package]\nversion = "1.2.3"', "toml"),
        ("Chart.yaml", "version: 1.2.3", "chart-yaml"),
        ("package.json", '{"name":"demo","version":"1.2.3"}', "package-json"),
    ],
)
def test_detector_generates_plain_regexp(tmp_path: Path, filename: str, content: str, name: str) -> None:
    (tmp_path / filename).write_text(content, encoding="utf-8")
    regexps, files = discover_version_files(tmp_path)
    assert files == {filename: name}
    assert re.findall(regexps[name], content, re.MULTILINE) == ["1.2.3"]


def test_init_scopes_json_rules_to_each_manifest(tmp_path: Path) -> None:
    Repo.init(tmp_path)
    originals = {}
    for folder, indent in [("web", "  "), ("cli", "\t"), ("lib", "  ")]:
        manifest = tmp_path / folder / "package.json"
        manifest.parent.mkdir()
        content = (
            "{\n"
            f'{indent}"scripts": {{"version": "echo original"}},\n'
            f'{indent}"version": "1.2.3",\n'
            f'{indent}"dependencies": {{\n'
            f'{indent}{indent}"version": "1.2.3"\n'
            f"{indent}}}\n"
            "}\n"
        )
        manifest.write_text(content, encoding="utf-8")
        originals[manifest] = content

    options = {"--project_dir": str(tmp_path), "--config_file": None}
    config = yaml.safe_load(initialize_project(options).read_text(encoding="utf-8"))
    files = config["VERSION_FILES"]
    assert files["web/package.json"] == files["lib/package.json"]
    assert files["web/package.json"] != files["cli/package.json"]
    version = Version(options)
    version.mark_version_files(version.find_version().advance_patch())
    for manifest, original in originals.items():
        assert manifest.read_text(encoding="utf-8") == original.replace("1.2.3", "1.2.4", 1)


def test_nested_version_alone_is_not_project_metadata(tmp_path: Path) -> None:
    (tmp_path / "package.json").write_text('{"scripts":{"version":"echo original"}}', encoding="utf-8")
    (tmp_path / "Chart.yaml").write_text("version: 1.2.3", encoding="utf-8")
    _, files = discover_version_files(tmp_path)
    assert files == {"Chart.yaml": "chart-yaml"}


def test_handwritten_rule_can_still_update_multiple_fields(tmp_path: Path) -> None:
    Repo.init(tmp_path)
    manifest = tmp_path / "package.json"
    original = '{"version":"1.2.3","other":{"version":"1.2.3"}}'
    manifest.write_text(original, encoding="utf-8")
    # Even the exact rule emitted by older releases is just a regex.
    config = {
        "REGEXPS": {"package-json": r"['\"]version['\"]\s*:\s*['\"](?P<version>[^'\"]+)['\"]"},
        "VERSION_FILES": {"package.json": "package-json"},
    }
    (tmp_path / ".version.yml").write_text(yaml.safe_dump(config), encoding="utf-8")
    version = Version({"--project_dir": str(tmp_path), "--config_file": None})
    version.mark_version_files(version.find_version().advance_patch())
    assert manifest.read_text(encoding="utf-8") == original.replace("1.2.3", "1.2.4")


@pytest.mark.parametrize("prefix", ["", '"name":"demo",'])
def test_compact_json_rule_does_not_match_later_nested_versions(tmp_path: Path, prefix: str) -> None:
    manifest = tmp_path / "package.json"
    original = "{" + prefix + '"version":"1.2.3"}'
    manifest.write_text(original, encoding="utf-8")
    regexps, files = discover_version_files(tmp_path)
    updated = original[:-1] + ',"scripts":{"version":"echo original"}}'
    assert re.findall(regexps[files["package.json"]], updated, re.MULTILINE) == ["1.2.3"]


@pytest.mark.parametrize(
    ("filename", "content"),
    [
        ("package.json", '{"version":"1.2.3","version":"1.2.3"}'),
        ("package.json", '{"scripts":{"version":"echo original"},"version":"1.2.3"}'),
        ("package.json", '{"version":"1.2.3",}'),
        ("package.json", '{"version":42}'),
        ("package.json", '{"other": {\n  "version":"1.2.3"\n}, "version":"1.2.3"}'),
        ("setup.py", 'setup(version="1.2.3")\nsetup(version="1.2.3")'),
    ],
)
def test_unsafe_detection_preserves_existing_config(tmp_path: Path, filename: str, content: str) -> None:
    (tmp_path / filename).write_text(content, encoding="utf-8")
    config = tmp_path / ".version.yml"
    config.write_text("keep: me\n", encoding="utf-8")
    with pytest.raises(ConfigurationError, match=re.escape(filename)):
        initialize_project({"--project_dir": str(tmp_path), "--force": True})
    assert config.read_text(encoding="utf-8") == "keep: me\n"
