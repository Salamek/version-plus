"""Create a Version+ configuration from common project metadata files."""

import os
import re
from collections import Counter
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any, TypedDict

import yaml

from version.exception import ConfigurationError
from version.version_file import PACKAGE_JSON_REGEXP, PackageVersion, match_version_file

IGNORED_DIRECTORIES = {
    ".git",
    ".hg",
    ".mypy_cache",
    ".pytest_cache",
    ".tox",
    ".venv",
    "build",
    "dist",
    "node_modules",
    "test",
    "tests",
    "venv",
}


class Detector(TypedDict):
    filenames: set[str]
    regexp: str


DETECTORS: dict[str, Detector] = {
    "python": {
        "filenames": {"__init__.py", "_version.py", "about.py", "version.py"},
        "regexp": r"__version__\s*=\s*['\"](?P<version>[^'\"]+)['\"]",
    },
    "toml": {
        "filenames": {"pyproject.toml", "Cargo.toml"},
        # A [project.scripts] entry can also be named "version".
        "regexp": r"^version\s*=\s*['\"](?P<version>[vV]?\d[^'\"]*)['\"]",
    },
    "package-json": {
        "filenames": {"package.json"},
        "regexp": PACKAGE_JSON_REGEXP,
    },
    "setup-py": {
        "filenames": {"setup.py"},
        "regexp": r"version\s*=\s*['\"](?P<version>[^'\"]+)['\"]",
    },
    "chart-yaml": {
        "filenames": {"Chart.yaml"},
        "regexp": r"^version\s*:\s*['\"]?(?P<version>[^'\"\s]+)['\"]?",
    },
}


def _candidate_files(project_dir: Path) -> Iterable[Path]:
    for root, directories, filenames in os.walk(project_dir):
        directories[:] = [directory for directory in directories if directory not in IGNORED_DIRECTORIES and not directory.endswith(".egg-info")]
        root_path = Path(root)
        for filename in filenames:
            yield root_path / filename


def _detector_for(path: Path) -> tuple[str, Detector] | None:
    for name, detector in DETECTORS.items():
        if path.name in detector["filenames"]:
            return name, detector
    return None


def discover_version_files(project_dir: Path) -> tuple[dict[str, str], dict[str, str]]:
    """Return regexps and matching project-relative version files."""
    regexps: dict[str, str] = {}
    version_files: dict[str, str] = {}
    found_versions: dict[str, str] = {}

    for path in _candidate_files(project_dir):
        detected = _detector_for(path)
        if not detected:
            continue
        name, detector = detected
        try:
            match = match_version_file(path, name, re.compile(detector["regexp"], re.MULTILINE), encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        if not match:
            continue

        relative_path = path.relative_to(project_dir).as_posix()
        regexps[name] = detector["regexp"]
        version_files[relative_path] = name
        found_versions[relative_path] = match.value if isinstance(match, PackageVersion) else match.group("version")

    if not version_files:
        msg = "No version strings found. Version+ currently detects pyproject.toml, Cargo.toml, package.json, setup.py, Chart.yaml, and Python __version__ values."
        raise ConfigurationError(msg)

    version_counts = Counter(found_versions.values())
    if len(version_counts) > 1:
        details = ", ".join(f"{path}={version}" for path, version in sorted(found_versions.items()))
        msg = f"Found version files with different versions ({details}). Make them agree and run `version init` again."
        raise ConfigurationError(msg)

    return regexps, version_files


def initialize_project(options: Mapping[str, Any]) -> Path:
    """Discover version files and write a conservative .version.yml."""
    project_dir = Path(options.get("--project_dir") or Path.cwd()).resolve()
    if not project_dir.is_dir():
        msg = f"Project directory {project_dir} not found"
        raise ConfigurationError(msg)

    config_option = options.get("--config_file")
    config_path = Path(config_option).resolve() if config_option else project_dir / ".version.yml"
    if config_path.exists() and not options.get("--force"):
        msg = f"Configuration {config_path} already exists; use --force to replace it"
        raise ConfigurationError(msg)

    regexps, version_files = discover_version_files(project_dir)
    config = {
        "GIT": {
            "AUTO_COMMIT": True,
            "AUTO_TAG": True,
            "AUTO_PUSH": False,
            "COMMIT_MESSAGE": "Release {version}",
        },
        "REGEXPS": regexps,
        "VERSION_FILES": version_files,
    }
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text(
        yaml.safe_dump(config, sort_keys=False, default_flow_style=False),
        encoding="utf-8",
    )
    return config_path
