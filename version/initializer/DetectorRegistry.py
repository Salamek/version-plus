"""Resolve configured detector references only when discovering version files."""

from importlib import import_module

from version.Config import InitializerConfig
from version.exception import ConfigurationError
from version.initializer.IDetector import IDetector


def _load_detector(reference: str) -> IDetector:
    class_name = reference.rsplit(".", maxsplit=1)[-1]
    detector_class = getattr(import_module(reference), class_name)
    if not isinstance(detector_class, type) or not issubclass(detector_class, IDetector) or detector_class.detect is IDetector.detect:
        msg = "Expected an IDetector subclass implementing detect()"
        raise TypeError(msg)
    detector = detector_class()
    if not isinstance(detector.name, str) or not detector.name.strip():
        msg = "Detector name must be a non-empty string"
        raise ValueError(msg)
    return detector


def resolve_detectors(config: InitializerConfig) -> dict[str, IDetector]:
    """Share one instance per configured reference within this discovery run."""
    instances: dict[str, IDetector] = {}
    detectors: dict[str, IDetector] = {}
    for filename, reference in config.detectors.items():
        if reference is None:
            continue
        if reference not in instances:
            try:
                instances[reference] = _load_detector(reference)
            except Exception as error:
                source = config.detector_sources.get(filename, "INITIALIZER.DETECTORS")
                msg = f"{source}: cannot load detector {reference} for {filename}: {error}"
                raise ConfigurationError(msg) from error
        detectors[filename] = instances[reference]
    return detectors
