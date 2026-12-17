from __future__ import annotations

import hashlib
import json
import time
import unittest
import unittest.mock
from collections.abc import Iterator
from typing import Any

from chest_sdk import _api, files
from chest_sdk.errors import CapabilityNotGranted, ChestError, StorageFull, TooLarge, Unavailable
from chest_sdk.testing import FakeChest, FakeFile

from .support import Stub, answering, browse

PNG = b"\x89PNG\r\n\x1a\n" + bytes(16)
PDF = b"%PDF-1.7\n%%EOF\n"


class FilesTest(unittest.TestCase):
    """The calls, with a fake Chest."""

    def setUp(self) -> None:
        self.chest = FakeChest(tool="web", public=True, files={"photos/cat.png": FakeFile(PNG, "image/png")})
        self.addCleanup(self.chest.close)

    def test_a_file_is_kept_read_listed_moved_and_deleted(self) -> None:
        kept = files.put("notes/a.txt", "héllo")
        self.assertEqual((kept.name, kept.type, kept.size, kept.sha256), ("notes/a.txt", "text/plain; charset=utf-8", 6, hashlib.sha256("héllo".encode()).hexdigest()))
        self.assertEqual(files.put("raw.bin", bytearray(b"\x01\x02")).type, "application/octet-stream")
        self.assertEqual(files.stat("notes/a.txt"), kept)
        self.assertEqual(files.get("photos/cat.png"), files.FileData(PNG, "image/png", len(PNG)))
        self.assertIsNone(files.get("none"))
        self.assertIsNone(files.stat("none"))
        self.assertEqual([f.name for f in files.list().files], ["notes/a.txt", "photos/cat.png", "raw.bin"])
        self.assertEqual([f.name for f in files.list(prefix="notes/").files], ["notes/a.txt"])
        self.assertEqual([f.name for f in files.list(after="notes/a.txt").files], ["photos/cat.png", "raw.bin"])
        self.assertIsNone(files.list().next)
        moved = files.move("notes/a.txt", "notes/b.txt")
        self.assertEqual((moved.name, moved.sha256), ("notes/b.txt", kept.sha256))
        with self.assertRaises(ChestError) as refused:
            files.move("notes/a.txt", "notes/c.txt")
        self.assertEqual((refused.exception.code, refused.exception.status), ("not_found", 404))
        self.assertTrue(files.delete("raw.bin"))
        self.assertFalse(files.delete("raw.bin"))
        self.assertEqual(self.chest.files["notes/b.txt"].data, "héllo".encode())

    def test_a_list_goes_on_after_a_page(self) -> None:
        for at in range(1001):
            self.chest.files[f"many/{at:04}"] = FakeFile(b"")
        page = files.list(prefix="many/")
        self.assertEqual((len(page.files), page.next), (1000, "many/0999"))
        last = files.list(prefix="many/", after=page.next)
        self.assertEqual(([f.name for f in last.files], last.next), (["many/1000"], None))

    def test_a_stream_gives_the_whole_file_in_pieces(self) -> None:
        data = bytes(range(256)) * 1024
        files.put("large.bin", data)
        stream = files.get_stream("large.bin")
        assert stream is not None
        self.assertEqual((stream.type, stream.size), ("application/octet-stream", len(data)))
        pieces = list(stream)
        self.assertGreater(len(pieces), 1)
        self.assertEqual(b"".join(pieces), data)
        self.assertIsNone(files.get_stream("none"))
        with files.get_stream("large.bin") or self.fail() as opened:
            next(opened)
        self.assertEqual(list(opened), [])

    def test_a_link_opens_the_file_as_it_was_signed(self) -> None:
        link = files.url("photos/cat.png")
        self.assertEqual(link.expires_in, 900)
        status, body, headers = browse("GET", link.url)
        self.assertEqual((status, body, headers["Content-Type"]), (200, PNG, "image/png"))
        saved = browse("GET", files.url("photos/cat.png", thumbnail=256, download=True).url)
        self.assertEqual(saved[2]["Content-Disposition"], 'attachment; filename="cat.png"')
        files.put("photos/cat.png", b"another", "image/png")
        self.assertEqual(browse("GET", link.url)[0], 404)
        files.put("notes.txt", "text")
        with self.assertRaises(ChestError) as refused:
            files.url("notes.txt", thumbnail=1024)
        self.assertEqual(refused.exception.code, "no_thumbnail")
        with self.assertRaises(ChestError) as refused:
            files.url("none")
        self.assertEqual(refused.exception.code, "not_found")

    def test_an_upload_takes_one_file_once_of_the_types_it_names(self) -> None:
        up = files.upload_url("photos/", types=["image/*"], max_size=1024)
        self.assertEqual((up.method, up.expires_in), ("PUT", 900))
        status, body, _ = browse("PUT", up.url, PNG, {"Content-Type": "image/png"})
        name = json.loads(body)["name"]
        self.assertEqual(status, 201)
        self.assertRegex(name, r"^photos/[0-9a-f]{20}\.png$")
        self.assertEqual((files.stat(name) or self.fail()).size, len(PNG))
        self.assertEqual(browse("PUT", up.url, PNG, {"Content-Type": "image/png"})[0], 403)
        cases: list[tuple[dict[str, Any], bytes, str, int]] = [
            ({"types": ["image/*"]}, PDF, "application/pdf", 415),
            ({"max_size": 4}, PNG, "image/png", 413),
            ({}, b"not an image", "image/png", 400),
            ({}, b"anything", "application/x-other", 201),
        ]
        for options, data, type, expected in cases:
            up = files.upload_url("photos/", **options)
            self.assertEqual(browse("PUT", up.url, data, {"Content-Type": type})[0], expected, (options, type))

    def test_a_visitor_uploads_into_a_folder_what_the_chest_recognises(self) -> None:
        up = files.upload_url("applications/", public=True, types=["application/pdf"])
        self.assertTrue(up.url.startswith("/_chest/files/upload/"))
        status, body, _ = browse("PUT", self.chest.address + up.url, PDF, {"Content-Type": "image/png"})
        self.assertEqual((status, json.loads(body)["type"]), (201, "application/pdf"))
        up = files.upload_url("applications/", public=True, types=["application/pdf"])
        self.assertEqual(browse("PUT", self.chest.address + up.url, b"text", {"Content-Type": "application/pdf"})[0], 415)
        with self.assertRaises(ChestError) as refused:
            files.upload_url("applications/", public=True, types=["text/plain"])
        self.assertEqual(refused.exception.code, "invalid_type")
        with FakeChest(), self.assertRaises(ChestError) as refused:
            files.upload_url("applications/", public=True, types=["application/pdf"])
        self.assertEqual((refused.exception.code, refused.exception.status), ("no_public_part", 409))

    def test_a_full_volume_an_object_too_large_and_a_version_without_files(self) -> None:
        self.chest.full = True
        with self.assertRaises(StorageFull):
            files.put("a", b"a")
        self.chest.full = False
        with self.assertRaises(TooLarge):
            files.put("a", bytes((32 << 20) + 1))
        with self.assertRaises(TooLarge):
            files.upload_url("a", max_size=(32 << 20) + 1)
        with FakeChest(capabilities=["members"]), self.assertRaises(CapabilityNotGranted):
            files.list()


class FilesCallsTest(unittest.TestCase):
    """What the client refuses before it asks, and what it makes of an
    answer that is not the Chest's."""

    def test_a_malformed_call_is_refused_before_anything_is_sent(self) -> None:
        long: Any = "a" * 101
        cases: list[tuple[str, Any]] = [
            *(("invalid_name", lambda name=name: files.put(name, b"")) for name in ("", "/a", "a/", ".a", "-a", "a//b", "a b", "é", "a/../b", long, "/".join("a" * 9), None)),
            ("invalid_name", lambda: files.get("a?b")),
            ("invalid_name", lambda: files.list(prefix="é")),
            ("invalid_name", lambda: files.list(after="../a")),
            ("invalid_name", lambda: files.move("a", "b/")),
            ("invalid_name", lambda: files.upload_url("a/" * 8)),
            ("invalid_name", lambda: files.upload_url("a", public=True, types=["image/png"])),
            ("invalid_type", lambda: files.put("a", b"", "text/plain\r\nX: y")),
            ("invalid_type", lambda: files.upload_url("a/", public=True)),
            ("invalid_type", lambda: files.upload_url("a", types="image/png")),
            ("invalid_type", lambda: files.upload_url("a", types=["image"])),
            ("invalid_type", lambda: files.upload_url("a", types=["image/png"] * 2)),
            ("invalid_type", lambda: files.upload_url("a", types=[f"image/{n}" for n in range(9)])),
            ("invalid_body", lambda: files.url("a", thumbnail=512)),  # type: ignore[arg-type]
            ("invalid_body", lambda: files.upload_url("a", max_size=0)),
            ("invalid_body", lambda: files.upload_url("a", expires_in=901)),
        ]
        with Stub(200, b"") as stub:
            for code, call in cases:
                with self.assertRaises(ChestError) as refused:
                    call()
                self.assertEqual((refused.exception.code, refused.exception.status), (code, 400))
            with self.assertRaises(TooLarge):
                files.upload_url("a", max_size=(512 << 20) + 1)
            for wrong in (lambda: files.put("a", 7), lambda: files.url("a", download="yes"), lambda: files.upload_url("a/", public="yes")):  # type: ignore[arg-type]
                with self.assertRaises(TypeError):
                    wrong()
        self.assertEqual(stub.asked, [])

    def test_what_is_not_the_chest_s_is_unavailable(self) -> None:
        good = {"name": "a", "type": "image/png", "size": 1, "sha256": "0" * 64, "updated": "2026-01-01T00:00:00Z", "width": 2, "height": 3}
        with answering(good):
            self.assertEqual(files.stat("a"), files.FileObject("a", "image/png", 1, "0" * 64, "2026-01-01T00:00:00Z", 2, 3))
        for change in ({"name": "b"}, {"name": "../a"}, {"size": -1}, {"size": True}, {"sha256": "0"}, {"width": 0}, {"height": None}, {"updated": 1}):
            with answering({**good, **change}), self.assertRaises(Unavailable):
                files.stat("a")
        with answering(good), self.assertRaises(Unavailable):
            files.put("a", b"")  # A 200 where a 201 is the Chest's.
        pages: list[Any] = [[], {"files": [], "more": 1}, {"files": {}, "next": None}, {"files": [], "next": 1}, {"files": [good] * 1001, "next": None}]
        for value in pages:
            with answering(value), self.assertRaises(Unavailable):
                files.list()
        token = "eyJ0b29sIjoid2ViIn0.c2lnbmF0dXJl"
        with answering({"url": f"https://web-chest.atelier.example/_chest/files/{token}", "expires_in": 900}):
            self.assertEqual(files.url("a").expires_in, 900)
        for url in (f"http://web-chest.atelier.example/_chest/files/{token}", f"http://127.0.0.1:1/_chest/files/{token}", f"https://web-chest.atelier.example/_chest/files/upload/{token}", "https://web-chest.atelier.example/_chest/files/x", f"javascript:alert(1)//_chest/files/{token}", None):
            with answering({"url": url, "expires_in": 900}), self.assertRaises(Unavailable):
                files.url("a")
        for answer in ({"url": f"/_chest/files/upload/{token}", "method": "PUT", "expires_in": 900}, {"url": f"https://a.example/_chest/files/upload/{token}", "method": "POST", "expires_in": 900}, {"url": f"https://a.example/_chest/files/upload/{token}", "method": "PUT", "expires_in": 901}):
            with answering(answer), self.assertRaises(Unavailable):
                files.upload_url("a")
        # A visitor's is a path, never another site's address.
        with answering({"url": f"https://elsewhere.example/_chest/files/upload/{token}", "method": "PUT", "expires_in": 900}), self.assertRaises(Unavailable):
            files.upload_url("a/", public=True, types=["image/png"])

    def test_a_file_cut_before_its_end_is_never_a_shorter_file(self) -> None:
        with Stub(200, lambda: [b"half"], {"Content-Length": "8"}):
            with self.assertRaises(Unavailable):
                files.get("a")
            stream = files.get_stream("a")
            assert stream is not None
            self.assertEqual(next(stream), b"half")
            with self.assertRaises(Unavailable):
                next(stream)

    def test_a_stream_that_stalls_is_unavailable_and_one_closed_ends_the_request(self) -> None:
        def slow() -> Iterator[bytes]:
            yield b"first"
            time.sleep(0.5)
            yield b"second"

        with Stub(200, slow), unittest.mock.patch.object(_api, "_STALL", 0.1):
            stream = files.get_stream("a")
            assert stream is not None
            self.assertEqual(next(stream), b"first")
            with self.assertRaises(Unavailable):
                next(stream)

        def endless() -> Iterator[bytes]:
            while True:
                yield bytes(1 << 16)

        with Stub(200, endless) as stub:
            stream = files.get_stream("a")
            assert stream is not None
            with stream:
                next(stream)
            self.assertTrue(stub.ended.wait(5))


if __name__ == "__main__":
    unittest.main()
