"""Only the author of an Issue comment controls the corresponding resident."""
import copy
import unittest

from city import accept, new_city
from test_city import post


class ParticipantIdentityTest(unittest.TestCase):
    def test_owner_has_played_newcomer_has_not(self):
        state = new_city()
        owner = post(101, "join builder", num=90)
        owner["author_association"] = "OWNER"
        accept(state, [owner])
        original = copy.deepcopy(state["people"]["101"])
        for uid, login in [(202, "New-Player"), (303, "Example_Test")]:
            entry = post(uid, "join farmer", num=uid+1)
            entry["user"]["login"] = login
            entry["author_association"] = "NONE"
            accept(state, [entry, owner])
            self.assertEqual(state["people"][str(uid)]["name"], login)
            self.assertEqual(state["claimed"][str(uid)], entry["id"])
        self.assertEqual(state["claimed"], {"101": 90, "202": 203, "303": 304})
        self.assertEqual(state["people"]["101"], original)

    def test_login_change_does_not_grant_an_extra_turn(self):
        state = new_city()
        first = post(101, "join builder", num=5)
        other = post(101, "leave", num=6)
        other["user"]["login"] = "Changed-Login"
        accept(state, [other, first])
        self.assertEqual(state["claimed"], {"101": 5})
        self.assertEqual(state["people"]["101"]["role"], "builder")

    def test_no_fallback_to_repository_owner_or_supplied_identity(self):
        state = new_city()
        missing = post(7, "join farmer")
        del missing["user"]["id"]
        invalid = post(8, "join farmer")
        invalid["user"]["login"] = "<unsafe>"
        accept(state, [missing, invalid, post(9, "join farmer @AnotherPlayer")])
        self.assertEqual(state["claimed"], {})
