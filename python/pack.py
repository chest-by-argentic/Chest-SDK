"""The wheel of chest_sdk, packed with Python alone.

A Chest builds a Python tool without any package index of its own: the
tool's requirements.txt names every wheel by its SHA-256, and the SDK is a
wheel of the tool's own vendor/ directory. That wheel must therefore be the
same bytes wherever it is packed: the files in order, stored as they are,
without a date nor a compressor's version.

    python3 python/pack.py <directory>     writes chest_sdk-<version>-py3-none-any.whl there

It is also the build backend of python/pyproject.toml (PEP 517), so that
``pip install ./python`` packs the same wheel and fetches nothing. The
version is the SDK's (package.json): both clients are released together."""

from __future__ import annotations

import base64
import hashlib
import json
import pathlib
import sys
import zipfile

_HERE = pathlib.Path(__file__).resolve().parent
_PACKAGE = "chest_sdk"
_SUMMARY = "The client a Chest server tool written in Python embeds"
_REQUIRES_PYTHON = ">=3.11"


def version() -> str:
    """The version of the SDK: its package.json's."""
    found = json.loads((_HERE.parent / "package.json").read_text(encoding="utf-8"))["version"]
    if not isinstance(found, str):
        raise ValueError("package.json has no version")
    return found


def _files() -> list[tuple[str, bytes]]:
    """What the wheel holds: the package's sources, the page's client and
    the typing marker, then its metadata."""
    info = f"{_PACKAGE}-{version()}.dist-info"
    sources = sorted(p for p in (_HERE / _PACKAGE).iterdir() if p.suffix in (".py", ".js") or p.name == "py.typed")
    files = [(f"{_PACKAGE}/{p.name}", p.read_bytes()) for p in sources]
    files.append((f"{info}/METADATA", f"Metadata-Version: 2.1\nName: chest-sdk\nVersion: {version()}\nSummary: {_SUMMARY}\nHome-page: https://github.com/chest-by-argentic/Chest-SDK\nAuthor: Argentic\nLicense: MIT\nRequires-Python: {_REQUIRES_PYTHON}\n".encode()))
    files.append((f"{info}/WHEEL", b"Wheel-Version: 1.0\nGenerator: chest-sdk pack.py\nRoot-Is-Purelib: true\nTag: py3-none-any\n"))
    record = "".join(f"{name},sha256={base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b'=').decode()},{len(data)}\n" for name, data in files)
    files.append((f"{info}/RECORD", (record + f"{info}/RECORD,,\n").encode()))
    return files


def pack(directory: str) -> str:
    """Writes the wheel in directory: its file's name."""
    name = f"{_PACKAGE}-{version()}-py3-none-any.whl"
    with zipfile.ZipFile(pathlib.Path(directory) / name, "w", zipfile.ZIP_STORED) as wheel:
        for path, data in _files():
            entry = zipfile.ZipInfo(path, (1980, 1, 1, 0, 0, 0))
            entry.create_system = 3
            entry.external_attr = 0o644 << 16
            wheel.writestr(entry, data)
    return name


# The build backend (PEP 517): pip asks for a wheel, and for nothing first.


def build_wheel(wheel_directory: str, config_settings: object = None, metadata_directory: object = None) -> str:
    return pack(wheel_directory)


def build_sdist(sdist_directory: str, config_settings: object = None) -> str:
    raise NotImplementedError("chest-sdk is released as a wheel: python3 pack.py <directory>")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: python3 pack.py <directory>")
    print(pack(sys.argv[1]))
