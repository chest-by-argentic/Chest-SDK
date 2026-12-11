from __future__ import annotations

import datetime
import os
import unittest
import unittest.mock

from chest_sdk import chest
from chest_sdk.database import database_url
from chest_sdk.errors import CapabilityNotGranted, ChestError
from chest_sdk.testing import FakeChest


class ChestTest(unittest.TestCase):
    def test_the_chest_is_what_its_environment_says(self) -> None:
        with FakeChest(tool="tasks", organization="Acme SAS", time_zone="Europe/Paris", language="fr", public=True):
            self.assertEqual((chest.organization_name(), chest.time_zone(), chest.language()), ("Acme SAS", "Europe/Paris", "fr"))
            self.assertEqual((chest.team_url(), chest.public_url()), ("https://tasks-chest.chest.test", "https://tasks.chest.test"))
            # The company's day: 23:30 UTC is already tomorrow in Paris.
            late = datetime.datetime(2026, 12, 31, 23, 30, tzinfo=datetime.timezone.utc)
            self.assertEqual(chest.today(late), datetime.date(2027, 1, 1))
            self.assertIsInstance(chest.today(), datetime.date)
            with self.assertRaises(ValueError):
                chest.today(datetime.datetime(2026, 12, 31, 23, 30))
        with FakeChest():
            self.assertIsNone(chest.public_url())
            self.assertEqual(chest.today(late), datetime.date(2026, 12, 31))

    def test_outside_a_chest_nothing_is_read_silently(self) -> None:
        with unittest.mock.patch.dict(os.environ, clear=True):
            for read in (chest.organization_name, chest.time_zone, chest.language, chest.team_url, chest.today):
                with self.assertRaises(ChestError) as refused:
                    read()
                self.assertEqual((refused.exception.code, refused.exception.status), ("not_in_chest", 500))
        for name, value in (("CHEST_ORGANIZATION", "A"), ("CHEST_ORGANIZATION", "Acme\nSAS"), ("CHEST_TIME_ZONE", "Europe/Nowhere"), ("CHEST_TIME_ZONE", "paris"), ("CHEST_LANGUAGE", "FR"), ("CHEST_TEAM_URL", "http://tasks.chest.test"), ("CHEST_TEAM_URL", "https://tasks.chest.test/chest"), ("CHEST_PUBLIC_URL", "tasks.chest.test")):
            with FakeChest(public=True), unittest.mock.patch.dict(os.environ, {name: value}), self.assertRaises(ChestError, msg=value):
                {"CHEST_ORGANIZATION": chest.organization_name, "CHEST_TIME_ZONE": chest.time_zone, "CHEST_LANGUAGE": chest.language, "CHEST_TEAM_URL": chest.team_url, "CHEST_PUBLIC_URL": chest.public_url}[name]()

    def test_the_environment_is_restored_when_the_fake_chest_closes(self) -> None:
        with unittest.mock.patch.dict(os.environ, {"CHEST_TOOL": "before", "CHEST_PUBLIC_URL": "https://before.example"}):
            os.environ.pop("CHEST_API", None)
            with FakeChest(tool="tasks"):
                self.assertEqual(os.environ["CHEST_TOOL"], "tasks")
                self.assertNotIn("CHEST_PUBLIC_URL", os.environ)
            self.assertEqual((os.environ["CHEST_TOOL"], os.environ["CHEST_PUBLIC_URL"]), ("before", "https://before.example"))
            self.assertNotIn("CHEST_API", os.environ)
        with self.assertRaises(ValueError):
            FakeChest(tool="Tasks")
        with self.assertRaises(ValueError):
            FakeChest(emits={"task.done": {"description": "A task is done", "data": {"task": "uuid"}}})


class DatabaseTest(unittest.TestCase):
    def test_the_address_is_the_chests_or_nothing(self) -> None:
        good = "postgres://t_tasks:s3cret@127.0.0.1:5432/t_tasks?sslmode=disable"
        draft = "postgres://pb_" + "a" * 26 + ":s3cret@127.0.0.1:6000/pb_" + "a" * 26 + "?sslmode=disable"
        for value in (good, draft):
            with unittest.mock.patch.dict(os.environ, {"DATABASE_URL": value}):
                self.assertEqual(database_url(), value)
        for value in ("", "postgres://t_tasks:s3cret@db.example:5432/t_tasks?sslmode=disable", "postgres://t_tasks@127.0.0.1:5432/t_tasks?sslmode=disable", "postgres://postgres:s3cret@127.0.0.1:5432/postgres?sslmode=disable", "postgres://t_tasks:s3cret@127.0.0.1:5432/other?sslmode=disable", "postgres://t_tasks:s3cret@127.0.0.1/t_tasks?sslmode=disable", "postgres://t_tasks:s3cret@127.0.0.1:99999/t_tasks?sslmode=disable", "postgres://t_tasks:s3cret@127.0.0.1:5432/t_tasks", "mysql://t_tasks:s3cret@127.0.0.1:5432/t_tasks?sslmode=disable", "postgres://t_tasks:s3cret@127.0.0.1:5432/t_tasks?sslmode=disable#x", good + "x" * 1024):
            with unittest.mock.patch.dict(os.environ, {"DATABASE_URL": value}), self.assertRaises(CapabilityNotGranted, msg=value):
                database_url()
        with unittest.mock.patch.dict(os.environ, clear=True), self.assertRaises(CapabilityNotGranted):
            database_url()


if __name__ == "__main__":
    unittest.main()
