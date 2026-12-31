import glob
import logging
import re
from collections.abc import Callable, Iterator, Mapping
from importlib import import_module
from pathlib import Path
from typing import Any

import yaml
from git import Git, InvalidGitRepositoryError, Repo
from git.remote import PushInfo

from version.enums.CommitTypeEnum import CommitTypeEnum
from version.exception import ConfigurationError, ProjectVersionError
from version.StrictVersion import StrictVersion
from version.version_file import PackageVersion, match_version_file


class Version:
    """
    Version class
    """

    VERSION_CONF_NAME = ".version.yml"
    log = logging.getLogger(__name__)

    def __init__(self, options: Mapping[str, Any]) -> None:
        """
        Constructor
        :param options: options passed by user
        """
        self._options = options
        self._regexps: dict[str, re.Pattern[str]] = {}
        self._imported_modules: dict[str, Callable[..., Any]] = {}
        self._project_dir = self._resolve_project_dir()
        self._config_file = self._resolve_config_file()
        self._config = self._load_config()
        self.validate_config(self._config)

        self.compile_regexps()

        self.import_modules()

        try:
            self.repo = Repo(self._project_dir)
        except InvalidGitRepositoryError as error:
            msg = f"Project directory {self._project_dir} is not a Git repository; run `git init` first"
            raise ConfigurationError(msg) from error
        self.git = Git(self._project_dir)

    def compile_regexps(self) -> None:
        """
        Precompile regexps
        :return:
        """
        for name, regexp in self._config["REGEXPS"].items():
            self._regexps[name] = re.compile(regexp, re.MULTILINE)

    def import_modules(self) -> None:
        to_import = []
        commit_parser = self._config.get("GIT", {}).get("COMMIT_PARSER")
        if commit_parser:
            to_import.append(commit_parser)

        to_import.extend(config["generator"] for config in self._config.get("CHANGE_LOGS", {}).values())

        for package_module in to_import:
            self._imported_modules[package_module] = self._import_and_return_package_module_class(package_module)

    @staticmethod
    def validate_config(config_dict: dict[str, Any]) -> None:
        """
        Validate configuration
        :param config_dict: dict containing configuration
        :return:
        """
        if "VERSION_FILES" not in config_dict:
            msg = "Required config section VERSION_FILES not found in config"
            raise ConfigurationError(msg)

        if not len(config_dict["VERSION_FILES"]):
            msg = "Required config section VERSION_FILES is empty"
            raise ConfigurationError(msg)

        if not len(config_dict["REGEXPS"]):
            msg = "Required config section REGEXPS is empty"
            raise ConfigurationError(msg)

        if config_dict.get("CHANGE_LOGS"):
            if not isinstance(config_dict["CHANGE_LOGS"], dict):
                msg = "CHANGE_LOGS must be a dictionary"
                raise ConfigurationError(msg)

            for change_log_config in config_dict["CHANGE_LOGS"].values():
                if "generator" not in change_log_config:
                    msg = "generator is required in CHANGE_LOGS item"
                    raise ConfigurationError(msg)

            if not config_dict.get("GIT", {}).get("COMMIT_PARSER"):
                msg = "GIT.COMMIT_PARSER is not specified and it si needed for CHANGE_LOGS generator"
                raise ConfigurationError(msg)

        # Check if all files have valid regexp names
        for file, regexp_name in config_dict["VERSION_FILES"].items():
            if regexp_name not in config_dict["REGEXPS"]:
                msg = f"Regexp name {regexp_name} not found for file {file}"
                raise ConfigurationError(msg)

    def get_project_dir(self) -> Path:
        """
        Return project dir
        :return:
        """
        return self._project_dir

    def _import_and_return_package_module_class(self, package_module: str) -> Callable[..., Any]:
        if ":" in package_module:
            package, package_class = package_module.split(":")
        else:
            package = package_module
            package_class = package_module.rsplit(".", maxsplit=1)[-1]

        imported_package = import_module(package)
        module_class: Callable[..., Any] = getattr(imported_package, package_class)
        return module_class

    def _resolve_project_dir(self) -> Path:
        """
        Finds project dir by option in configuration or by passed parameter
        :return:
        """
        selected = self._options["--project_dir"]
        project_dir = Path(selected).resolve() if selected else Path.cwd()
        if not project_dir.is_dir():
            msg = f"Project DIR {selected} resolved to {project_dir} not found"
            raise ConfigurationError(msg)
        return project_dir

    def get_config_file(self) -> Path:
        """
        Return config file
        :return:
        """
        return self._config_file

    def _resolve_config_file(self) -> Path:
        """
        Find config file in default location (project root) or by passed argument
        :return:
        """
        selected = self._options["--config_file"]
        config_file = Path(selected).resolve() if selected else self._project_dir / self.VERSION_CONF_NAME
        if not config_file.is_file():
            msg = f"Project config file {selected} resolved to {config_file} not found" if selected else "Project config file not found"
            raise ConfigurationError(msg)
        return config_file

    def get_config(self) -> dict[str, Any]:
        return self._config

    def _load_config(self) -> dict[str, Any]:
        config = yaml.safe_load(self.get_config_file().read_bytes())
        if not isinstance(config, dict):
            msg = "Project configuration must be a dictionary"
            raise ConfigurationError(msg)

        git_config = config.setdefault("GIT", {})
        git_config.setdefault("AUTO_COMMIT", True)
        git_config.setdefault("AUTO_TAG", True)
        git_config.setdefault("AUTO_PUSH", True)
        git_config.setdefault("COMMIT_MESSAGE", "New version {version}")
        return config

    def find_changelog(self) -> None:
        if self._config.get("CHANGE_LOGS"):
            for change_log_file, change_log_generator in self._config["CHANGE_LOGS"].items():
                print(change_log_file)
                print(change_log_generator)

    def _version_files(self) -> Iterator[tuple[Path, str]]:
        for path, regexp_name in self._config["VERSION_FILES"].items():
            pattern = self._project_dir / path
            # Keep support for absolute globs and glob's handling of hidden files.
            for found in glob.iglob(str(pattern), recursive=True):  # noqa: PTH207
                yield Path(found), regexp_name

    @staticmethod
    def _matched_version(match: re.Match[str] | PackageVersion) -> str:
        if isinstance(match, PackageVersion):
            return match.value
        groups = match.groupdict()
        if "version" in groups:
            return match.group("version")

        version = f"{groups['major']}.{groups['minor']}.{groups.get('patch') or '0'}"
        if groups.get("prerelease") and groups.get("prerelease_num"):
            version += groups["prerelease"][0] + groups["prerelease_num"]
        return version

    def find_version(self) -> StrictVersion:
        """Find the current project version and check for mismatches."""
        versions: dict[Path, StrictVersion] = {}
        for path, regexp_name in self._version_files():
            if path in versions:
                continue
            match = match_version_file(path, regexp_name, self._regexps[regexp_name])
            if not match:
                self.log.warning('No version match for file %s with regexp named "%s"', path, regexp_name)
                continue

            raw_version = self._matched_version(match)
            parsed_version = StrictVersion(raw_version)
            versions[path] = parsed_version
            display = raw_version if raw_version == str(parsed_version) else f"{raw_version} (corrected to {parsed_version})"
            self.log.info("Found version file %s with version %s", path, display)

        if not versions:
            msg = "No version files found!"
            raise ProjectVersionError(msg)

        # Make sure that all found versions match
        versions_values = list(versions.values())
        if not all(x == versions_values[0] for x in versions_values):
            for file_path, unique_version in versions.items():
                self.log.error("File %s has a different version: %s", file_path, unique_version)

            raise ProjectVersionError

        return next(iter(versions.values()))

    def generate_change_log(self, version: StrictVersion, from_version: StrictVersion | None = None, dry: bool = False) -> list[Path]:  # noqa: FBT001, FBT002 - preserve positional dry
        files = []
        if self._config.get("CHANGE_LOGS"):
            commit_parser_module = self._config["GIT"]["COMMIT_PARSER"]

            for change_log_file, change_log_generator_info in self._config["CHANGE_LOGS"].items():
                change_log_path = self._project_dir / change_log_file
                message_types = change_log_generator_info.get("types")
                change_log_generator = self._imported_modules[change_log_generator_info["generator"]](
                    self.git,
                    change_log_path,
                    [CommitTypeEnum(mt) for mt in message_types] if message_types else [CommitTypeEnum.FEAT, CommitTypeEnum.FIX],
                    **change_log_generator_info.get("arguments", {}),
                )

                if not from_version:
                    # Try to get from version from change log
                    from_version = change_log_generator.get_last_version()

                commit_parser = self._imported_modules[commit_parser_module](self.git, from_version, version)

                parsed_versions = commit_parser.get_parsed_versions()
                if dry:
                    print(f"New changelog ({change_log_file}):")
                    print(change_log_generator.generate(parsed_versions, True))  # noqa: FBT003 - positional plugin API
                else:
                    change_log_generator.generate(parsed_versions)
                    files.append(change_log_path)

        return files

    def mark_version_files(self, version: StrictVersion, dry: bool = False) -> list[Path]:  # noqa: FBT001, FBT002 - preserve positional dry
        """
        Mark version files with specified version
        :param version: version to set
        :param dry: is dry run ?
        :return: list
        """

        def replace_function(match: re.Match[str]) -> str:
            groups = match.groupdict()
            if "version" in groups:
                replacements = {"version": str(version)}
            else:
                replacements = {
                    "major": str(version.major),
                    "minor": str(version.minor),
                    "patch": str(version.micro),
                    "prerelease": version.pre[0] if version.pre else "",
                    "prerelease_num": str(version.pre[1]) if version.pre else "",
                }

            # Replace only captured spans, right to left so earlier offsets stay valid.
            result = match.group()
            for name, value in reversed(replacements.items()):
                if groups.get(name) is not None:
                    start, end = match.span(name)
                    result = result[: start - match.start()] + value + result[end - match.start() :]
            return result

        processed_files: set[Path] = set()
        modified_files = []
        for path, regexp_name in self._version_files():
            if path in processed_files:
                continue
            processed_files.add(path)
            match = match_version_file(path, regexp_name, self._regexps[regexp_name])
            if not match:
                self.log.warning("No version match for file %s", path)
            elif dry:
                self.log.info("DRY RUN: I would modify %s to %s", path, version)
            else:
                if isinstance(match, PackageVersion):
                    path.write_bytes(match.replace(str(version)).encode("utf-8"))
                else:
                    path.write_text(match.re.sub(replace_function, match.string))
                modified_files.append(path)

        return modified_files

    def build_commit_message(self, version: StrictVersion) -> str:
        """
        Build commit message
        :param version: version to put into commit message
        :return: str
        """
        template: str = self._config["GIT"]["COMMIT_MESSAGE"]
        return template.format(version=version)

    def get_uncommited_modified_files(self) -> list[str]:
        """Return tracked paths with staged or unstaged changes."""
        # Porcelain v1 prefixes each path with two status codes and a space.
        # Disable rename detection so each NUL-delimited record has one path.
        status = str(self.git.status("--porcelain=v1", "--untracked-files=no", "--no-renames", "-z"))
        return [entry[3:] for entry in status.split("\0") if entry]

    def mark(self) -> None:
        """
        Mark project version files vit version specified by argument
        :return: None
        """
        # Check if we have all files commited
        uncommited_modified_files = self.get_uncommited_modified_files()
        if len(uncommited_modified_files) and not self._options["--force"]:
            self.log.error("There are uncommitted changes: %s", uncommited_modified_files)
            return

        current_version = self.find_version()

        if self._options["<version>"].startswith("+"):
            modifier = {
                1: "advance_patch",
                2: "advance_minor",
                3: "advance_major",
            }.get(self._options["<version>"].count("+"))

            if not modifier:
                self.log.error('Wrong number of "+"')
                return
            by = 1
            found_by = re.match(r"^\+{1,3}(\d+)$", self._options["<version>"])
            if found_by:
                by = int(found_by.group(1))

            set_version = getattr(current_version, modifier)(by)
        else:
            try:
                set_version = StrictVersion(self._options["<version>"])
            except ValueError:
                self.log.error("Invalid version string %s", self._options["<version>"])  # noqa: TRY400 - user input error
                return

        if current_version >= set_version and not self._options["--force"]:
            self.log.error("Current version is >= to new version (%s >= %s), use --force to override this check", current_version, set_version)
            return

        print(f"Change version from {current_version} to {set_version} ?")
        if self._options["--dry"]:
            self.log.warning("THIS IS DRY RUN, NOTHING WILL BE CHANGED")
        if self._config["GIT"]["AUTO_COMMIT"]:
            print("GIT.AUTO_COMMIT is ENABLED")
        if self._config["GIT"]["AUTO_TAG"]:
            print("GIT.AUTO_TAG is ENABLED")
        if self._config["GIT"]["AUTO_PUSH"]:
            print("GIT.AUTO_PUSH is ENABLED")
        print(f'GIT.COMMIT_MESSAGE will be "{self.build_commit_message(set_version)}"')

        if self._options["--all_yes"] or self._options["--dry"]:
            self.log.debug("Auto YES")
        else:
            ok = input("(y/n) [y]") or "y"
            if ok.strip() == "n":
                print("Maybe next time... BYE!")
                return
        modified_version_files = self.mark_version_files(set_version, dry=self._options["--dry"])
        modified_change_log_files = self.generate_change_log(set_version, dry=self._options["--dry"])
        modified_files = modified_version_files + modified_change_log_files
        self.log.debug("Modified files: %s", modified_files)
        self.log.info("%d version files and %d changelog files modified for %s", len(modified_version_files), len(modified_change_log_files), set_version)

        if not self._options["--dry"]:
            self._release(set_version, modified_files)

    def _release(self, version: StrictVersion, modified_files: list[Path]) -> None:
        git_config = self._config["GIT"]
        if git_config["AUTO_COMMIT"]:
            self.repo.index.add(modified_files)
            self.repo.index.commit(self.build_commit_message(version))
            self.log.info("%d files committed", len(modified_files))

        if git_config["AUTO_TAG"]:
            self.repo.create_tag(str(version), message=self.build_commit_message(version))
            self.log.info("Tag %s has been created", version)

        auto_push = git_config["AUTO_PUSH"]
        remote_name = "origin" if auto_push is True else auto_push
        if not isinstance(remote_name, str):
            return

        try:
            remote = self.repo.remote(remote_name)
        except ValueError as error:
            msg = f"Push origin {remote_name} not found"
            raise ConfigurationError(msg) from error

        results = remote.push()
        if results and not any(result.flags & PushInfo.ERROR for result in results):
            self.log.info("Changes pushed to %s", remote_name)
            if git_config["AUTO_TAG"]:
                remote.push(str(version))
                self.log.info("Tag pushed to %s", remote_name)

    def status(self) -> None:
        """
        Print version status
        :return:
        """
        print(f"Current version is {self.find_version()}")
