from version.initializer.detectors.RegexDetector import RegexDetector


class Python(RegexDetector):
    name = "python"
    pattern = r"""^[ \t]*__version__\s*=\s*['"](?P<version>[^'"]+)['"]"""
