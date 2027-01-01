"""Typed Version+ application settings."""

from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_DETECTORS: dict[str, str | None] = {
    "__init__.py": "version.initializer.detectors.Python",
    "_version.py": "version.initializer.detectors.Python",
    "about.py": "version.initializer.detectors.Python",
    "version.py": "version.initializer.detectors.Python",
    "setup.py": "version.initializer.detectors.PythonSetup",
    "pyproject.toml": "version.initializer.detectors.Toml",
    "Cargo.toml": "version.initializer.detectors.Toml",
    "Chart.yaml": "version.initializer.detectors.HelmChart",
    "package.json": "version.initializer.detectors.PackageJson",
}

DEFAULT_IGNORED_DIRECTORIES = (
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
)


@dataclass
class InitializerConfig:
    detectors: dict[str, str | None] = field(default_factory=DEFAULT_DETECTORS.copy)
    ignored_directories: set[str] = field(default_factory=lambda: set(DEFAULT_IGNORED_DIRECTORIES))
    # Keep the originating file for diagnostics when an import fails.
    detector_sources: dict[str, Path] = field(default_factory=dict, repr=False, compare=False)


@dataclass
class Config:
    initializer: InitializerConfig = field(default_factory=InitializerConfig)
