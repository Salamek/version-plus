from version.initializer.detectors.RegexDetector import RegexDetector


class PythonSetup(RegexDetector):
    name = "setup-py"
    pattern = r"""\bversion\s*=\s*['"](?P<version>[^'"]+)['"]"""
