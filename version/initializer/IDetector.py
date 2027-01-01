from version.initializer.models import DetectedVersion


class IDetector:
    name: str

    def detect(self, contents: str) -> DetectedVersion | None:
        """Return a plain regex and captured version, or None if absent."""
        raise NotImplementedError
