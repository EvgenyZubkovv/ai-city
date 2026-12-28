"""Local resident permissions never imply consent to an interview or a paid ad."""
from types import SimpleNamespace
import unittest
import city
import resident
from test_city import post


class MediaPermission(unittest.TestCase):
    def test_media_is_opt_in_and_requires_current_city(self):
        s = city.new_city()
        gh = SimpleNamespace(uid="1", login="Tester-1")
        s["people"]["1"] = dict(city.person(gh.login, "producer"), coins=20)
        cfg = dict(id=1, chat=False, pr=False)
        self.assertIsNone(resident.context(s, [], cfg, {})["media"])
        self.assertFalse(resident.allowed(s, gh, "open budni"))
        self.assertTrue(resident.allowed(s, gh, "work"))
        self.assertFalse(resident.allowed(s, gh, "work", "air news"))
        self.assertTrue(resident.allowed(s, gh, "open budni", civic=True, allow_media=True))
        city.accept(s, [post(1, "open budni")])
        city.resolve(s, "2026-01-01T10:00:00Z")
        self.assertFalse(resident.allowed(s, gh, "air news", civic=True))
        self.assertTrue(resident.allowed(s, gh, "air news", "air news", civic=True, allow_media=True))
        self.assertFalse(resident.allowed(s, gh, "air news /idea new Эфир", allow_media=True))
        self.assertIn("budni", resident.context(s, [], dict(cfg, media=True), {})["media"]["channels"])
        self.assertFalse(s["media"]["bookings"])
        del s["media"]
        self.assertFalse(resident.allowed(s, gh, "air news", allow_media=True))
        self.assertIsNone(resident.media_context(s, gh.uid))

    def test_ad_spend_and_guest_consent_checked_even_when_chat_is_allowed(self):
        s = city.new_city()
        for uid, role in ((1, "producer"), (2, "teacher"), (3, "producer")):
            s["people"][str(uid)] = dict(city.person(f"Tester-{uid}", role), coins=20)
        city.accept(s, [post(1, "open budni"), post(2, "open school"), post(3, "open wave")])
        city.resolve(s, "2026-01-01T10:00:00Z")
        city.accept(s, [post(1, "ad offer school 3", 2), post(3, "air talk 2 tax", 2)])
        city.resolve(s, "2026-01-01T14:00:00Z")
        gh = SimpleNamespace(uid="2", login="Tester-2")
        self.assertIn("wave", resident.media_context(s, "2")["invitations"])
        for cmd in ("guest yes wave", "ad accept budni"):
            self.assertFalse(resident.allowed(s, gh, cmd))
            self.assertTrue(resident.allowed(s, gh, cmd, allow_media=True))
        self.assertNotIn("paid", s["media"]["ads"]["budni"])
