"""Create a Version+ configuration from common project metadata files."""

import os
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

import yaml

from version.Config import InitializerConfig
from version.ConfigLoader import ConfigLoader
from version.exception import ConfigurationError
from version.initializer.DetectorRegistry import resolve_detectors


def _candidate_files(project_dir: Path, ignored_directories: set[str]) -> Iterable[Path]:
    for root, directories, filenames in os.walk(project_dir):
        directories[:] = [directory for directory in directories if directory not in ignored_directories and not directory.endswith(".egg-info")]
        root_path = Path(root)
        directories.sort()
        for filename in sorted(filenames):
            yield root_path / filename


def _register_rule(regexps: dict[str, str], name: str, pattern: str) -> str:
    """Reuse a rule unless another file needs a different layout."""
    key = name
    suffix = 2
    while key in regexps and regexps[key] != pattern:
        key = f"{name}-{suffix}"
        suffix += 1
    regexps[key] = pattern
    return key


def discover_version_files(project_dir: Path, *, config: InitializerConfig | None = None) -> tuple[dict[str, str], dict[str, str]]:
    """Return regexps and matching project-relative version files."""
    if config is None:
        config = ConfigLoader.load_config().initializer
    detectors = resolve_detectors(config)
    regexps: dict[str, str] = {}
    version_files: dict[str, str] = {}
    found_versions: dict[str, str] = {}

    for path in _candidate_files(project_dir, config.ignored_directories):
        detector = detectors.get(path.name)
        if detector is None:
            continue
        try:
            contents = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue

        relative_path = path.relative_to(project_dir).as_posix()
        try:
            detected = detector.detect(contents)
        except ConfigurationError as error:
            msg = f"{relative_path}: {error}. Configure this file manually in .version.yml."
            raise ConfigurationError(msg) from error
        if detected is None:
            continue
        version_files[relative_path] = _register_rule(regexps, detector.name, detected.pattern)
        found_versions[relative_path] = detected.version

    if not version_files:
        msg = "No version strings found. Configured filenames: " + (", ".join(sorted(detectors)) or "none")
        raise ConfigurationError(msg)

    if len(set(found_versions.values())) > 1:
        details = ", ".join(f"{path}={version}" for path, version in sorted(found_versions.items()))
        msg = f"Found version files with different versions ({details}). Make them agree and run `version init` again."
        raise ConfigurationError(msg)

    return regexps, version_files


def initialize_project(options: Mapping[str, Any], *, config: InitializerConfig | None = None) -> Path:
    """Discover version files and write a conservative .version.yml."""
    project_dir = Path(options.get("--project_dir") or Path.cwd()).resolve()
    if not project_dir.is_dir():
        msg = f"Project directory {project_dir} not found"
        raise ConfigurationError(msg)

    config_option = options.get("--config_file")
    project_config_path = Path(config_option).resolve() if config_option else project_dir / ".version.yml"
    if project_config_path.exists() and not options.get("--force"):
        msg = f"Configuration {project_config_path} already exists; use --force to replace it"
        raise ConfigurationError(msg)

    regexps, version_files = discover_version_files(project_dir, config=config)
    project_config = {
        "GIT": {
            "AUTO_COMMIT": True,
            "AUTO_TAG": True,
            "AUTO_PUSH": False,
            "COMMIT_MESSAGE": "Release {version}",
        },
        "REGEXPS": regexps,
        "VERSION_FILES": version_files,
    }
    project_config_path.parent.mkdir(parents=True, exist_ok=True)
    project_config_path.write_text(
        yaml.safe_dump(project_config, sort_keys=False, default_flow_style=False),
        encoding="utf-8",
    )
    return project_config_path
