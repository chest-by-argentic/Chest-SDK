import base64
from datetime import datetime, timezone
import hashlib
import hmac
import json
import os
import time
import unittest

from chest_sdk import ActionGuard, ChestError, chest, read_member


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _sign_member(token: str, payload: dict) -> str:
    hdr = _b64url(json.dumps({"alg": "HS256", "typ": "JWT"}).encode("utf-8"))
    pay = _b64url(json.dumps(payload).encode("utf-8"))
    key = hmac.new(token.encode("utf-8"), b"chest-member-v1", hashlib.sha256).digest()
    sig = _b64url(hmac.new(key, f"{hdr}.{pay}".encode("ascii"), hashlib.sha256).digest())
    return f"{hdr}.{pay}.{sig}"


class TestPythonSdk(unittest.TestCase):
    def setUp(self) -> None:
        self._orig = dict(os.environ)

    def tearDown(self) -> None:
        os.environ.clear()
        os.environ.update(self._orig)

    def test_chest_env_and_today(self) -> None:
        os.environ["CHEST_ORGANIZATION"] = "Argentic SARL"
        os.environ["CHEST_TIME_ZONE"] = "Europe/Paris"
        os.environ["CHEST_LANGUAGE"] = "fr"
        os.environ["CHEST_TEAM_URL"] = "https://cal.acme.argentic.work"
        self.assertEqual(chest.organization_name, "Argentic SARL")
        self.assertEqual(chest.language, "fr")
        # 23:30 UTC on Dec 9 is already Dec 10 in Europe/Paris (UTC+1).
        self.assertEqual(chest.today(datetime(2026, 12, 9, 23, 30, tzinfo=timezone.utc)), "2026-12-10")

        del os.environ["CHEST_ORGANIZATION"]
        with self.assertRaises(ChestError):
            _ = chest.organization_name

    def test_read_member_verification(self) -> None:
        token = "a" * 48
        os.environ["CHEST_TOKEN"] = token
        os.environ["CHEST_TOOL"] = "calendar"
        now = int(time.time())
        payload = {
            "iss": "https://acme.argentic.work",
            "aud": "calendar",
            "iat": now - 5,
            "exp": now + 60,
            "sub": "mbr_" + "A" * 26,
            "given_name": "Paul",
            "family_name": "Witczak",
            "name": "Paul Witczak",
            "picture": "",
            "role": "editor",
            "admin": True,
            "builder": True,
            "groups": ["grp_" + "B" * 26],
            "language": "fr",
            "time_zone": "Europe/Paris",
        }
        jwt = _sign_member(token, payload)
        m = read_member({"X-Chest-Member": jwt})
        self.assertIsNotNone(m)
        assert m is not None
        self.assertEqual(m.id, "mbr_" + "A" * 26)
        self.assertEqual(m.name, "Paul Witczak")
        self.assertTrue(m.is_admin)

        # Wrong audience or forged signature must return None.
        self.assertIsNone(read_member({"X-Chest-Member": jwt[:-1] + ("A" if jwt[-1] != "A" else "B")}))
        os.environ["CHEST_TOOL"] = "other"
        self.assertIsNone(read_member({"X-Chest-Member": jwt}))

    def test_action_guard_replay(self) -> None:
        g = ActionGuard(max_entries=2)
        exp = time.time() + 60
        self.assertTrue(g.check("jti-1", exp))
        self.assertFalse(g.check("jti-1", exp))
        self.assertTrue(g.check("jti-2", exp))
        self.assertTrue(g.check("jti-3", exp))


if __name__ == "__main__":
    unittest.main()
