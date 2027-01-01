"""Load Version+ application settings, independent of project .version.yml files."""

import os
import sys
from collections.abc import Iterable, Mapping
from pathlib import Path

import yaml
from platformdirs import PlatformDirs

from version.Config import Config, InitializerConfig
from version.exception import ConfigurationError


def _basename(value: object) -> bool:
    return isinstance(value, str) and value not in {"", ".", ".."} and "/" not in value and "\\" not in value


def _module_name(value: object) -> bool:
    return isinstance(value, str) and all(part.isidentifier() for part in value.split("."))


class ConfigLoader:
    @staticmethod
    def default_paths() -> tuple[Path, Path]:
        dirs = PlatformDirs("version-plus", appauthor=False, roaming=True)
        if sys.platform == "win32":
            system = dirs.site_config_path
        elif sys.platform == "darwin":
            system = Path("/Library/Application Support/version-plus")
        else:
            system = Path("/etc/version-plus")

        xdg = Path(os.environ.get("XDG_CONFIG_HOME", ""))
        user = xdg / "version-plus" if xdg.is_absolute() else dirs.user_config_path
        # Older platformdirs versions accept relative XDG paths. Never load detectors from the working directory.
        if not user.is_absolute():
            user = Path.home() / ".config/version-plus"
        return system / "config.yml", user / "config.yml"

    @classmethod
    def load_config(cls, *, paths: Iterable[Path] | None = None) -> Config:
        """Apply each file in order to a fresh set of typed defaults."""
        config = Config()
        for path in cls.default_paths() if paths is None else paths:
            try:
                data = yaml.safe_load(path.read_bytes())
            except FileNotFoundError:
                continue
            except (OSError, UnicodeError, yaml.YAMLError) as error:
                msg = f"Cannot read {path}: {error}"
                raise ConfigurationError(msg) from error

            if data is None:
                continue
            if not isinstance(data, dict):
                msg = f"{path}: expected a YAML mapping"
                raise ConfigurationError(msg)
            if "INITIALIZER" in data:
                cls._apply_initializer(config.initializer, data["INITIALIZER"], path)
        return config

    @staticmethod
    def _apply_initializer(config: InitializerConfig, settings: object, path: Path) -> None:
        if not isinstance(settings, Mapping):
            msg = f"{path}: INITIALIZER must be a mapping"
            raise ConfigurationError(msg)

        unknown = settings.keys() - {"DETECTORS", "IGNORED_DIRECTORIES"}
        if unknown:
            msg = f"{path}: unknown INITIALIZER settings: {', '.join(map(str, unknown))}"
            raise ConfigurationError(msg)

        extra = settings.get("IGNORED_DIRECTORIES", [])
        if not isinstance(extra, list) or not all(_basename(item) for item in extra):
            msg = f"{path}: INITIALIZER.IGNORED_DIRECTORIES must be a list of directory names"
            raise ConfigurationError(msg)
        config.ignored_directories.update(extra)

        entries = settings.get("DETECTORS", {})
        if not isinstance(entries, dict):
            msg = f"{path}: INITIALIZER.DETECTORS must map filenames to detectors"
            raise ConfigurationError(msg)
        for filename, reference in entries.items():
            if not _basename(filename) or (reference is not None and not _module_name(reference)):
                msg = f"{path}: invalid detector for {filename!r}; expected a filename and a dotted Python module name or null"
                raise ConfigurationError(msg)
            config.detectors[filename] = reference
            config.detector_sources[filename] = path
