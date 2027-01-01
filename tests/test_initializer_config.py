from pathlib import Path

import pytest
import yaml
from git import Repo

from tests.test_cli import run_cli
from version.Config import Config, InitializerConfig
from version.ConfigLoader import ConfigLoader
from version.exception import ConfigurationError
from version.initializer import discover_version_files, initialize_project
from version.initializer.DetectorRegistry import resolve_detectors


@pytest.fixture
def user_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    path = tmp_path / "config/version-plus/config.yml"
    path.parent.mkdir(parents=True)
    return path


def test_layered_initializer_settings(tmp_path: Path, user_config: Path) -> None:
    system_config = tmp_path / "system.yml"
    system_config.write_text(
        """INITIALIZER:
  DETECTORS:
    manifest.json: version.initializer.detectors.PackageJson
    meta.py: missing.system.detector
    package.json: missing.system.detector
  IGNORED_DIRECTORIES: [vendor]
""",
        encoding="utf-8",
    )
    user_config.write_text(
        """INITIALIZER:
  DETECTORS:
    meta.py: version.initializer.detectors.Python
    package.json: null
    Chart.yaml: version.initializer.detectors.Toml
  IGNORED_DIRECTORIES: [generated]
""",
        encoding="utf-8",
    )
    (tmp_path / "manifest.json").write_text('{"version":"1.0.0"}', encoding="utf-8")
    (tmp_path / "meta.py").write_text('__version__ = "1.0.0"', encoding="utf-8")
    (tmp_path / "package.json").write_text('{"version":"2.0.0"}', encoding="utf-8")
    (tmp_path / "Chart.yaml").write_text('version = "1.0.0"', encoding="utf-8")
    for folder in ("vendor", "generated", "node_modules"):
        (tmp_path / folder).mkdir()
        (tmp_path / folder / "manifest.json").write_text('{"version":"3.0.0"}', encoding="utf-8")

    config = ConfigLoader.load_config(paths=[system_config, user_config])
    _, files = discover_version_files(tmp_path, config=config.initializer)
    assert files == {"manifest.json": "package-json", "meta.py": "python", "Chart.yaml": "toml"}
    assert "package.json" in Config().initializer.detectors
    assert "meta.py" not in Config().initializer.detectors


def test_registry_shares_instances_only_within_one_run() -> None:
    config = Config().initializer
    config.detectors["other.py"] = "version.initializer.detectors.Python"
    first = resolve_detectors(config)
    assert first["other.py"] is first["__init__.py"] is first["version.py"]
    assert first["Cargo.toml"] is first["pyproject.toml"]
    assert first["setup.py"] is not first["version.py"]
    assert resolve_detectors(config)["version.py"] is not first["version.py"]


def test_registry_uses_only_configured_references() -> None:
    config = InitializerConfig(detectors={"custom.yaml": "version.initializer.detectors.HelmChart", "Chart.yaml": None})
    detectors = resolve_detectors(config)
    assert set(detectors) == {"custom.yaml"}
    assert detectors["custom.yaml"].name == "chart-yaml"


@pytest.mark.parametrize(
    "settings",
    [
        "[invalid",
        "[]",
        "DETECTORS: []",
        "DETECTORS: {foo: missing.detector}",
        "DETECTORS: {foo: version.StrictVersion}",
        "DETECTORS: {foo: version.initializer.detectors.Python:module}",
        "DETECTORS: {foo: true}",
        "DETECTORS: {foo/bar: null}",
        "IGNORED_DIRECTORIES: vendor",
        "IGNORED_DIRECTORIES: [null]",
    ],
)
def test_invalid_settings_preserve_project_config(tmp_path: Path, user_config: Path, settings: str) -> None:
    user_config.write_text(f"INITIALIZER:\n  {settings}\n", encoding="utf-8")
    existing = tmp_path / ".version.yml"
    existing.write_text("keep: me", encoding="utf-8")
    with pytest.raises(ConfigurationError) as error:
        initialize_project({"--project_dir": str(tmp_path), "--force": True}, config=ConfigLoader.load_config(paths=[user_config]).initializer)
    assert str(user_config) in str(error.value)
    assert existing.read_text(encoding="utf-8") == "keep: me"


def test_only_init_loads_user_config(tmp_path: Path, user_config: Path) -> None:
    Repo.init(tmp_path)
    user_config.write_text(
        "INITIALIZER:\n  DETECTORS:\n    manifest.json: version.initializer.detectors.PackageJson\n",
        encoding="utf-8",
    )
    manifest = tmp_path / "manifest.json"
    manifest.write_text('{"version":"1.2.3"}', encoding="utf-8")
    result = run_cli(tmp_path, "init", "-c", "custom.yml")
    assert result.returncode == 0, result.stdout + result.stderr
    config = yaml.safe_load((tmp_path / "custom.yml").read_text(encoding="utf-8"))
    assert config["VERSION_FILES"] == {"manifest.json": "package-json"}
    assert set(config) == {"GIT", "REGEXPS", "VERSION_FILES"}

    user_config.write_text("INITIALIZER: [broken", encoding="utf-8")
    status = run_cli(tmp_path, "status", "-c", "custom.yml")
    assert status.returncode == 0, status.stdout + status.stderr
    assert "Current version is 1.2.3" in status.stdout
    preview = run_cli(tmp_path, "+", "--dry", "-c", "custom.yml")
    assert preview.returncode == 0, preview.stdout + preview.stderr
    assert "1.2.4" in preview.stdout
