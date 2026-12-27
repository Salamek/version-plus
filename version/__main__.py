def main() -> None:
    """Run the Version command-line interface."""
    from version.bin.version import main as _main  # noqa: PLC0415 - importing the CLI configures logging

    _main()


if __name__ == "__main__":  # pragma: no cover
    main()
