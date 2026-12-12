from __future__ import annotations

import hashlib
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest
import venv
import zipfile

HERE = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
import pack  # noqa: E402


class WheelTest(unittest.TestCase):
    def test_the_wheel_is_the_same_bytes_every_time_and_holds_the_package_typed(self) -> None:
        with tempfile.TemporaryDirectory() as one, tempfile.TemporaryDirectory() as two:
            name = pack.pack(one)
            self.assertEqual(name, f"chest_sdk-{pack.version()}-py3-none-any.whl")
            self.assertEqual(pack.pack(two), name)
            first, second = (pathlib.Path(d, name).read_bytes() for d in (one, two))
            self.assertEqual(hashlib.sha256(first).hexdigest(), hashlib.sha256(second).hexdigest())
            with zipfile.ZipFile(pathlib.Path(one, name)) as wheel:
                self.assertIsNone(wheel.testzip())
                names = wheel.namelist()
                self.assertEqual(sorted(n for n in names if n.startswith("chest_sdk/")), sorted(f"chest_sdk/{p.name}" for p in (HERE / "chest_sdk").iterdir() if p.suffix == ".py" or p.name == "py.typed"))
                self.assertIn("chest_sdk/py.typed", names)
                self.assertTrue(all(entry.compress_type == zipfile.ZIP_STORED and entry.date_time == (1980, 1, 1, 0, 0, 0) for entry in wheel.infolist()))
                self.assertIn(f"Version: {pack.version()}\n", wheel.read(f"chest_sdk-{pack.version()}.dist-info/METADATA").decode())
        self.assertEqual(pack.version(), json.loads((HERE.parent / "package.json").read_text())["version"])

    def test_pip_installs_the_wheel_as_a_chest_does_and_the_tool_imports_it(self) -> None:
        # As a Chest's build installs it: from the file, by its hash, with
        # no index and no source to build.
        with tempfile.TemporaryDirectory() as work:
            name = pack.pack(work)
            digest = hashlib.sha256(pathlib.Path(work, name).read_bytes()).hexdigest()
            pathlib.Path(work, "requirements.txt").write_text(f"./{name} --hash=sha256:{digest}\n")
            venv.create(pathlib.Path(work, ".venv"), with_pip=True)
            python = str(pathlib.Path(work, ".venv/bin/python"))
            pip = subprocess.run([python, "-m", "pip", "install", "--no-index", "--require-hashes", "--only-binary=:all:", "--no-cache-dir", "--disable-pip-version-check", "-r", "requirements.txt"], cwd=work, capture_output=True, text=True)
            self.assertEqual(pip.returncode, 0, pip.stdout + pip.stderr)
            imported = subprocess.run([python, "-I", "-c", "import chest_sdk, importlib.metadata, importlib.resources\nfrom chest_sdk import actions, chest, database, errors, events, member, members, notifications, schedules, testing\nprint(importlib.metadata.version('chest-sdk'), importlib.resources.files('chest_sdk').joinpath('py.typed').is_file())"], cwd=work, capture_output=True, text=True)
            self.assertEqual(imported.stdout.strip(), f"{pack.version()} True", imported.stderr)


if __name__ == "__main__":
    unittest.main()
