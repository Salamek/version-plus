from version.initializer.detectors.RegexDetector import RegexDetector


class Toml(RegexDetector):
    name = "toml"
    # A [project.scripts] entry can also be named "version".
    pattern = r"""^version\s*=\s*['"](?P<version>[vV]?\d[^'"]*)['"]"""
