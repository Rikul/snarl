"""snarl: code health scores per file and per function."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("snarl-code")  # single source: pyproject.toml
except PackageNotFoundError:  # running from a source tree that isn't installed
    __version__ = "0.0.0+unknown"
