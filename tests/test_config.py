import os
import sys
from pathlib import Path

import pytest

from version.Config import DEFAULT_DETECTORS, Config, InitializerConfig
from version.ConfigLoader import ConfigLoader
from version.exception import ConfigurationError


@pytest.mark.parametrize("xdg", [None, "", "relative"])
def test_native_config_paths(monkeypatch: pytest.MonkeyPatch, xdg: str | None) -> None:
    if xdg is None:
        monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    else:
        monkeypatch.setenv("XDG_CONFIG_HOME", xdg)
    if sys.platform == "win32":
        system, user = Path(os.environ["PROGRAMDATA"]), Path(os.environ["APPDATA"])
    elif sys.platform == "darwin":
        system, user = Path("/Library/Application Support"), Path.home() / "Library/Application Support"
    else:
        system, user = Path("/etc"), Path.home() / ".config"
    assert ConfigLoader.default_paths() == (system / "version-plus/config.yml", user / "version-plus/config.yml")


def test_absolute_xdg_only_overrides_user_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    system, _ = ConfigLoader.default_paths()
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    assert ConfigLoader.default_paths() == (system, tmp_path / "version-plus/config.yml")


def test_load_config_merges_typed_settings_without_importing_detectors(tmp_path: Path) -> None:
    system = tmp_path / "system.yml"
    user = tmp_path / "user.yml"
    system.write_text("INITIALIZER:\n  DETECTORS: {foo: missing.Foo, bar: missing.Bar}\n  IGNORED_DIRECTORIES: [vendor]", encoding="utf-8")
    user.write_text("INITIALIZER:\n  DETECTORS: {foo: null}\n  IGNORED_DIRECTORIES: [generated]", encoding="utf-8")
    config = ConfigLoader.load_config(paths=[system, tmp_path / "missing.yml", user])
    assert isinstance(config, Config)
    assert isinstance(config.initializer, InitializerConfig)
    assert config.initializer.detectors == {**DEFAULT_DETECTORS, "foo": None, "bar": "missing.Bar"}
    assert config.initializer.detector_sources == {"foo": user, "bar": system}
    assert {"vendor", "generated", "node_modules"} <= config.initializer.ignored_directories


def test_defaults_are_independent() -> None:
    config = ConfigLoader.load_config(paths=[])
    config.initializer.detectors["package.json"] = None
    config.initializer.ignored_directories.clear()
    other = ConfigLoader.load_config(paths=[])
    assert other.initializer.detectors["package.json"] == "version.initializer.detectors.PackageJson"
    assert "node_modules" in other.initializer.ignored_directories


def test_unrelated_sections_are_ignored(tmp_path: Path) -> None:
    path = tmp_path / "config.yml"
    path.write_text("OTHER: 123", encoding="utf-8")
    assert ConfigLoader.load_config(paths=[path]) == Config()


def test_invalid_root_identifies_source(tmp_path: Path) -> None:
    path = tmp_path / "config.yml"
    path.write_text("[]", encoding="utf-8")
    with pytest.raises(ConfigurationError, match="expected a YAML mapping") as error:
        ConfigLoader.load_config(paths=[path])
    assert str(path) in str(error.value)
