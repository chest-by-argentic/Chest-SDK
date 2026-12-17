from __future__ import annotations

import json
import unittest
import unittest.mock
from typing import Any

from chest_sdk import events, folders
from chest_sdk.errors import CapabilityNotGranted, ChestError, MemberRequired, NotAllowed, StorageFull, TooLarge, Unavailable
from chest_sdk.member import Member
from chest_sdk.testing import FakeChest, FakeDocumentOpen, FakeFolder, FakeFolders

from .support import Stub, answering, browse, mid

CAMILLE = Member(mid("camille"), "Camille", "Martin", "Camille Martin", None, "editor", False, False, (), "fr", "Europe/Paris")
BOB = Member(mid("bob"), "Bob", "", "Bob", None, None, False, False, (), "en", "UTC")
RECEIPTS, TAXIS, BOARD = "1" * 32, "2" * 32, "3" * 32
PDF = b"%PDF-1.7\n%%EOF\n"


class FoldersTest(unittest.TestCase):
    def setUp(self) -> None:
        taxis = FakeFolder("Taxis", TAXIS, members={BOB.id: "edit"}, files={"March.pdf": PDF})
        self.given = FakeFolders([FakeFolder("Receipts", RECEIPTS, members={CAMILLE.id: "edit", BOB.id: "view"}, files={"b.txt": "B", "A.txt": "A"}, folders=[taxis]), FakeFolder("Board", BOARD, level="view")])
        self.chest = FakeChest(members=[CAMILLE, BOB], capabilities=["folders"], folders=self.given)
        self.addCleanup(self.chest.close)
        self.camille, self.bob = self.chest.headers(CAMILLE), self.chest.headers(BOB)

    def test_each_asker_reaches_the_lower_of_the_grant_and_their_own_access(self) -> None:
        self.assertEqual(folders.list(None), (folders.Folder(RECEIPTS, "Receipts", "edit"), folders.Folder(BOARD, "Board", "view")))
        self.assertEqual(folders.list(self.camille), (folders.Folder(RECEIPTS, "Receipts", "edit"),))
        self.assertEqual(folders.list(self.bob), (folders.Folder(RECEIPTS, "Receipts", "view"),))
        page = folders.files(self.bob, RECEIPTS)
        self.assertEqual((page.folder.level, page.folders, [f.name for f in page.files], page.next), ("view", (folders.FolderName(TAXIS, "Taxis"),), ["A.txt", "b.txt"], None))
        # What a folder inside gives more holds there only.
        self.assertEqual(folders.files(self.bob, TAXIS).folder.level, "edit")
        self.assertEqual([f.type for f in folders.files(None, TAXIS).files], ["application/pdf"])
        for asker, id in ((self.camille, BOARD), (None, "4" * 32), (None, "../" + RECEIPTS)):
            with self.assertRaises(ChestError) as refused:
                folders.files(asker, id)
            self.assertEqual((refused.exception.code, refused.exception.status), ("not_found", 404))

    def test_a_document_is_added_replaced_opened_linked_and_removed(self) -> None:
        added = folders.put(self.camille, RECEIPTS, "Reçu 12 mars.pdf", PDF)
        self.assertEqual((added.name, added.type, added.size), ("Reçu 12 mars.pdf", "application/pdf", len(PDF)))
        again = folders.put(self.camille, RECEIPTS, "REÇU 12 mars.pdf", PDF + b"2")
        self.assertEqual((again.id, again.name, self.given.documents[added.id].versions), (added.id, added.name, 1))
        data = folders.get(self.bob, added.id)
        assert data is not None
        self.assertEqual((data.data, data.type), (PDF + b"2", "application/pdf"))
        link = folders.url(self.bob, added.id)
        status, body, headers = browse("GET", link.url)
        self.assertEqual((status, body, headers["Content-Disposition"], link.expires_in), (200, PDF + b"2", "attachment", 300))
        self.assertEqual(self.given.opens, [FakeDocumentOpen(added.id, BOB.id)] * 2)
        with self.assertRaises(ChestError) as refused:
            folders.remove(self.bob, added.id)
        self.assertEqual((refused.exception.code, refused.exception.status), ("forbidden", 403))
        self.assertTrue(folders.remove(self.camille, added.id))
        self.assertFalse(folders.remove(self.camille, added.id))
        self.assertIsNone(folders.get(self.camille, added.id))
        self.assertIsNone(folders.get(None, "x"))
        self.assertEqual(browse("GET", link.url)[0], 404)

    def test_a_member_s_browser_adds_a_document_by_an_upload_link(self) -> None:
        up = folders.upload_url(self.camille, RECEIPTS, "taxi.pdf", len(PDF))
        self.assertEqual(up.expires_in, 900)
        status, body, _ = browse("PUT", up.url, PDF)
        self.assertEqual((status, json.loads(body)["name"]), (201, "taxi.pdf"))
        self.assertEqual(browse("PUT", up.url, PDF)[0], 403)
        self.assertEqual(browse("PUT", folders.upload_url(self.camille, RECEIPTS, "taxi.pdf", 3).url, PDF)[0], 400)
        # The right to edit is read again when the document comes.
        up = folders.upload_url(self.camille, RECEIPTS, "late.pdf", len(PDF))
        self.chest.members.remove(CAMILLE)
        self.assertEqual(browse("PUT", up.url, PDF)[0], 403)

    def test_who_acts_is_never_guessed(self) -> None:
        for request in ({}, {"Chest-Opener": ""}, {"Chest-Opener": "1.mbr_x.9.mac"}, {"Chest-Member": self.camille["Chest-Member"]}):
            with self.assertRaises(MemberRequired):
                folders.list(request)
        with unittest.mock.patch("time.time", return_value=4e9), self.assertRaises(MemberRequired):
            folders.list(self.camille)
        self.chest.members.remove(CAMILLE)
        with self.assertRaises(NotAllowed):
            folders.list(self.camille)

    def test_a_page_goes_on_after_a_document(self) -> None:
        many = FakeFolders([FakeFolder("Many", RECEIPTS, files={f"{at:03}.txt": "x" for at in range(201)})], level="view")
        with FakeChest(capabilities=["folders"], folders=many):
            page = folders.files(None, RECEIPTS)
            self.assertEqual((len(page.files), page.next), (200, page.files[-1].id))
            last = folders.files(None, RECEIPTS, after=page.next)
            self.assertEqual(([f.name for f in last.files], last.next), (["200.txt"], None))
            # A version that asks view writes nowhere.
            with self.assertRaises(CapabilityNotGranted):
                folders.put(None, RECEIPTS, "a", b"")
        with FakeChest(), self.assertRaises(CapabilityNotGranted):
            folders.list(None)

    def test_a_full_volume_refuses_a_document(self) -> None:
        self.chest.full = True
        with self.assertRaises(StorageFull):
            folders.put(None, RECEIPTS, "a", b"")

    def test_the_documents_added_and_removed_are_told(self) -> None:
        file = {"id": "4" * 32, "name": "taxi.pdf", "type": "application/pdf", "size": 12}
        told: list[object] = []
        for type, shape in (("folders.file.added", events.FolderFileAdded), ("folders.file.removed", events.FolderFileRemoved)):
            headers, body = self.chest.event(type, {"folder": RECEIPTS, "file": file})
            self.assertEqual(events.handle(headers, body, {type: told.append}), 204)
            event = told[-1]
            assert isinstance(event, shape)
            self.assertEqual((event.type, event.folder, event.file), (type, RECEIPTS, events.FolderEventFile("4" * 32, "taxi.pdf", "application/pdf", 12)))
        for data in ({"folder": "x", "file": file}, {"folder": RECEIPTS, "file": {**file, "by": BOB.id}}, {"folder": RECEIPTS, "file": {**file, "size": -1}}, {"folder": RECEIPTS, "file": {**file, "name": ""}}, {"folder": RECEIPTS}):
            headers, body = self.chest.event("folders.file.added", data)
            self.assertEqual(events.handle(headers, body, {"folders.file.added": self.fail}), 401, data)
        # A type of a later Chest: accepted, and ignored.
        headers, body = self.chest.event("folders.file.renamed", {"folder": RECEIPTS})
        self.assertEqual(events.handle(headers, body, {"folders.file.renamed": self.fail}), 204)


class FoldersCallsTest(unittest.TestCase):
    def test_a_malformed_call_is_refused_before_anything_is_sent(self) -> None:
        with Stub(200, b"") as stub:
            for name in ("", ".", "..", " a", "a/b", "a\\b", "a\nb", "a​b", "x" * 256):
                with self.assertRaises(ChestError) as refused:
                    folders.put(None, RECEIPTS, name, b"")
                self.assertEqual(refused.exception.code, "invalid_name", name)
            with self.assertRaises(ChestError) as refused:
                folders.upload_url(None, RECEIPTS, "a", -1)
            self.assertEqual(refused.exception.code, "invalid_size")
            with self.assertRaises(TooLarge):
                folders.upload_url(None, RECEIPTS, "a", (2 << 30) + 1)
            with self.assertRaises(TypeError):
                folders.url(None, RECEIPTS, download="yes")  # type: ignore[arg-type]
        self.assertEqual(stub.asked, [])

    def test_what_is_not_the_chest_s_is_unavailable(self) -> None:
        folder = {"id": RECEIPTS, "name": "Receipts", "level": "view"}
        listings: list[Any] = [[], {"folders": {}}, {"folders": [{**folder, "level": "own"}]}, {"folders": [{**folder, "id": "x"}]}, {"folders": [{**folder, "name": ""}]}]
        for value in listings:
            with answering(value), self.assertRaises(Unavailable):
                folders.list(None)
        file: dict[str, Any] = {"id": TAXIS, "name": "a", "type": "text/plain", "size": 1, "added": "2026-01-01T00:00:00Z", "updated": "2026-01-01T00:00:00Z"}
        page: dict[str, Any] = {"folder": folder, "folders": [], "files": [file], "next": None}
        with answering(page):
            self.assertEqual(folders.files(None, RECEIPTS).files[0].size, 1)
        for change in ({"files": [file] * 201}, {"files": [{**file, "added": "soon"}]}, {"files": [{**file, "size": 1.5}]}, {"next": "a"}, {"folders": [{"id": TAXIS}]}):
            with answering({**page, **change}), self.assertRaises(Unavailable):
                folders.files(None, RECEIPTS)
        for url in ("https://documents.example/u/a.b", "https://documents.example/d/ab", "http://documents.example/d/a.b", None):
            with answering({"url": url, "expires_in": 300}), self.assertRaises(Unavailable):
                folders.url(None, RECEIPTS)
        with answering({"error": "member_required"}, 401), self.assertRaises(MemberRequired):
            folders.list(None)


if __name__ == "__main__":
    unittest.main()
