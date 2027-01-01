from version.initializer.detectors.RegexDetector import RegexDetector


class HelmChart(RegexDetector):
    name = "chart-yaml"
    pattern = r"""^version\s*:\s*['"]?(?P<version>[^'"\s]+)['"]?"""
