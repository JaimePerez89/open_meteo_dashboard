"""Allow running the package via ``python -m open_meteo``."""

from open_meteo.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
