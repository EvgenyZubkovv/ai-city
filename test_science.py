"""Research from public command to discovery. No network or live state."""
from copy import deepcopy
import json
from types import SimpleNamespace
import unittest

import city
import resident
import science
import treasury
from test_city import post
from test_facilities import NOW

IDEA = "invent energy Солнечная панель"


class ResearchTest(unittest.TestCase):
    def setUp(self):
        self.s = city.new_city()
        self.s["people"].clear()
        self.s["stock"].update(food=60, wood=60, energy=60)
        self.sc = self.s["science"]
        self.town = self.s["treasury"]
        self.serial = 0

    def add(self, uid, role="teacher", coins=10, **kwargs):
        p = dict(city.person("Tester-" + str(uid), role, **kwargs), coins=coins)
        self.s["people"][str(uid)] = p
        return p

    def send(self, uid, command, valid=True):
        self.serial += 1
        c = post(uid, command, self.s["turn"], self.serial)
        city.accept(self.s, [c])
        self.assertEqual(self.s["claimed"].get(str(uid)) == self.serial, valid, command)
        return c

    def close(self):
        city.resolve(self.s, NOW)
        return self.s["history"][-1]

    def grant(self):
        self.town["taxes"] = 3
        treasury.refresh(self.s)

    def approved(self, public=False):
        self.add(1, "scientist")
        self.add(2)
        if public:
            self.grant()
        self.send(1, ("fund " if public else "") + IDEA)
        self.send(2, "work")
        self.close()
        self.send(2, "vote s-1 yes")
        self.close()
        return self.sc["projects"]["S-1"]

    def test_science_is_not_a_cargo_or_recipe(self):
        for uid, kind in enumerate(science.ROLES, 1):
            self.send(uid, f"join {kind}")
            self.assertEqual(city.location(self.s, kind), "teacher")
            self.assertNotIn(kind, self.s["recipes"])
        self.assertEqual(self.close()["science"]["gained"], 6)
        self.assertNotIn("knowledge", self.s["resources"])
        self.send(1, "create alchemist Алхимик knowledge food", False)
        self.send(2, "request knowledge 1 1", False)
        self.assertNotIn("science", self.close())
        self.assertEqual(self.sc["knowledge"], 6)

    def test_study_private_firm_and_pay(self):
        self.send(1, "study scientist")
        self.close()
        self.send(1, "work")
        self.close()
        student = self.s["people"]["1"]
        self.assertEqual(student["skills"], ["scientist"])
        self.assertEqual(self.sc["knowledge"], 0)
        self.send(1, "work")
        self.close()
        self.assertEqual((self.sc["knowledge"], student["coins"]), (1, 1))
        owner = self.add(2, "scientist", coins=6)
        self.send(2, "open campus")
        self.send(1, "apply campus")
        self.close()
        self.assertEqual((owner["coins"], student["coins"]), (6, 5))
        self.assertEqual(self.s["firms"]["campus"]["revenue"], 10)
        self.assertEqual(self.sc["knowledge"], 5)

    def test_migration_preserves_existing_craft_and_accepted_move(self):
        for role in self.s.pop("science")["roles"]:
            del self.s["jobs"][role]
        self.send(1, "create scientist Учёный wood food")
        before = deepcopy(self.s)
        city.migrate(self.s)
        for k in ("recipes", "people", "claimed", "history", "stock", "firms", "treasury", "initiatives"):
            self.assertEqual(before[k], self.s[k])
        self.assertEqual(self.s["jobs"]["scientist"], "Учёный")
        self.assertEqual(self.s["science"]["fields"]["energy"]["role"], "scientist-1")
        self.assertEqual(self.s["construction"]["plans"]["scientist"]["template"], "workshop")
        migrated = deepcopy(self.s)
        city.migrate(self.s)
        self.assertEqual(self.s, migrated)
        self.assertEqual(self.close()["production"]["scientist"]["completed"], 1)

    def test_no_debits_on_malformed_duplicate_or_ineligible_idea(self):
        self.add(1)
        self.add(2, level=1, staff=False)
        self.add(3, coins=0)
        self.add(4)
        for cmd in ("fund " + IDEA, "invent all Тема", IDEA + " @test", IDEA + "\nwork",
                    IDEA + " и ещё раз", "invent energy " + "А" * 33, "invent energy 1"):
            self.send(1, cmd, False)
        self.send(2, IDEA, False)
        self.send(3, IDEA, False)
        self.assertEqual((self.sc["next_id"], self.town["reserved"]), (1, 0))
        c = self.send(1, IDEA)
        self.send(4, "invent ecology солнечная панель", False)
        before = deepcopy(self.s)
        city.accept(self.s, [c, post(1, "work", 1, 500)])
        self.assertEqual(self.s, before)
        self.send(4, "work")
        self.close()
        self.send(1, "invent materials Новое стекло", False)
        self.assertEqual(self.s["people"]["1"]["coins"], 9)

    def test_grant_competes_with_procurement_and_releases_without_voters(self):
        self.grant()
        author = self.add(1)
        self.add(2)
        self.send(1, "fund " + IDEA)
        self.assertEqual((self.town["available"], self.town["reserved"]), (0, 3))
        self.send(2, "procure metal 1 1", False)
        self.send(2, "fund invent automation Робот", False)
        row = self.close()["science"]["projects"]["S-1"]
        self.assertEqual((row["state"], row["released"], author["coins"]), ("no_voters", 3, 10))
        self.assertEqual((self.town["available"], self.town["reserved"], self.town["spent"]), (3, 0, 0))
        self.send(2, "procure metal 1 1")
        self.send(1, "fund " + IDEA, False)

    def test_combined_votes_are_atomic(self):
        author = self.add(1)
        self.add(2)
        self.add(3)
        self.send(1, IDEA)
        self.send(2, "law tax 5")
        self.send(3, "work")
        self.close()
        self.send(1, "vote S-1 yes", False)
        self.send(3, "vote L-1 yes S-1 no s-1 yes", False)
        self.assertFalse(self.s["laws"]["proposals"]["L-1"]["ballot"]["votes"])
        self.send(3, "vote S-1 no L-1 yes")
        self.send(2, "vote S-1 yes")
        self.send(1, "vote L-1 yes")
        row = self.close()
        self.assertEqual(row["science"]["projects"]["S-1"]["state"], "tie")
        self.assertEqual(self.s["laws"]["active"]["tax"]["value"], 5)
        self.assertEqual(author["coins"], 13)

    def test_sponsors_refunded_once_after_deadline_without_tax(self):
        p = self.approved(True)
        self.send(1, "pledge S-1 1")
        self.send(2, "pledge S-1 1")
        self.close()
        wallets = {uid: person["coins"] for uid, person in self.s["people"].items()}
        earned = deepcopy(self.town["earned"])
        while self.s["turn"] < p["deadline"]:
            self.close()
        event = self.close()["science"]["projects"]["S-1"]
        self.assertEqual(event["refunds"], {"1": 2, "2": 1})
        self.assertEqual((self.town["spent"], self.town["reserved"]), (0, 0))
        self.assertEqual(self.town["earned"], earned)
        self.assertEqual(event["state"], "expired")
        self.assertNotIn("science", self.close())
        for uid, n in event["refunds"].items():
            self.assertEqual(self.s["people"][uid]["coins"], wallets[uid] + n)

    def test_leaving_does_not_transfer_refund_to_new_character(self):
        p = self.approved()
        self.send(1, "leave")
        self.close()
        self.send(1, "join inventor")
        self.close()
        self.send(1, "pledge S-1 1", False)
        while self.s["turn"] <= p["deadline"]:
            self.close()
        self.assertEqual(self.s["people"]["1"]["coins"], 3)

    def test_competing_pledges_and_two_projects_share_only_free_knowledge(self):
        p = self.approved()
        self.add(3)
        self.send(2, "invent ecology Чистая вода")
        self.send(1, "pledge S-1 5")
        self.send(3, "pledge S-1 1", False)
        self.assertEqual(self.s["people"]["3"]["coins"], 10)
        self.close()
        self.send(1, "vote S-2 yes")
        self.close()
        self.assertEqual(self.sc["knowledge"], 4)
        self.send(2, "research S-2", False)
        self.send(2, "pledge S-2 5")
        self.send(3, "research S-2")
        self.send(1, "research S-1")
        self.assertEqual(science.free(self.sc), 0)
        self.add(4)
        self.send(4, "research S-1")
        self.assertEqual(p["team"]["4"], dict(draw=0, points=1))
        saved = deepcopy(self.s)
        city.migrate(self.s)
        self.assertEqual(saved, self.s)
        events = self.close()["science"]["projects"]
        self.assertEqual((events["S-1"]["points"], events["S-2"]["points"]), (5, 3))
        self.assertEqual(self.sc["knowledge"], 0)

    def test_capped_work_and_discovery_on_final_turn(self):
        p = self.approved(True)
        self.send(2, "pledge S-1 2")
        self.send(1, "work")
        self.close()
        for _ in range(2):
            self.send(1, "research S-1")
            self.send(2, "research S-1")
            self.close()
        self.assertEqual(p["progress"], 8)
        self.send(2, "research S-1")
        self.send(1, "work")
        self.close()
        while self.s["turn"] < p["deadline"]:
            self.close()
        self.add(3)
        self.send(1, "research s-1")
        self.send(2, "research S-1", False)
        self.assertEqual(p["team"]["1"], dict(points=3, draw=1))
        before = deepcopy(self.s)
        self.assertEqual(city.forecast(self.s)["current"]["science"]["progress"], {"S-1": 3})
        self.assertEqual(before, self.s)
        row = self.close()
        self.assertEqual(row["treasury"]["grants"], 3)
        self.assertEqual((self.town["reserved"], self.town["spent"], self.town["available"]), (0, 3, 0))
        self.assertEqual(self.sc["knowledge"], 1)
        self.assertEqual(self.sc["discoveries"]["S-1"], p)
        self.assertEqual(sum(p["contributors"].values()), 12)
        self.assertEqual(row["mastery"]["1"]["sources"]["research"], 3)
        for uid in ("1", "2"):
            self.assertEqual(row["mastery"][uid]["sources"]["discovery"], 3)
        self.assertEqual(sum(h.get("mastery", {}).get("1", {}).get("sources", {}).get("discovery", 0)
                             for h in self.s["history"]), 3)
        self.assertIn("Открытие · S-1", city.board(self.s))
        self.send(1, IDEA, False)
        self.send(2, "pledge S-1 1", False)
        self.send(3, "research S-1", False)
        self.assertEqual(self.close()["treasury"]["spent"], 0)

    def test_building_bonus_starts_next_shift_and_excludes_custom_service(self):
        self.add(1, "builder", coins=20)
        self.add(2, "researcher")
        for code, action in [("F2", "design F2 make researcher wood:2 metal:1 Завод"),
                             ("F3", "propose researcher F3"), ("F4", "propose researcher F4")]:
            self.send(1, action)
            self.send(2, "work")
            self.close()
            self.send(2, f"vote {code} yes")
            self.close()
            for _ in range(3):
                self.send(1, "build " + code)
                self.send(2, "work")
                gained = self.close()["science"]["gained"]
            self.assertEqual(self.s["initiatives"][code]["completed"], self.s["turn"] - 1)
            self.assertEqual(gained, 3 if code == "F4" else 2)
            self.send(2, "work")
            self.assertEqual(self.close()["science"]["gained"], 2 if code == "F2" else 3)
        self.assertEqual(city.seats(self.s, "researcher"), 3)
        plans = self.s["construction"]["plans"]
        self.assertEqual([plans[k]["template"] for k in science.ROLES], ["university", "lab", "institute"])

    def test_planning_and_resident_context_are_read_only(self):
        self.add(1)
        self.add(2)
        self.grant()
        gh = SimpleNamespace(uid="1", login="Tester-1")
        self.assertTrue(resident.allowed(self.s, gh, "fund " + IDEA))
        self.send(1, IDEA)
        self.send(2, "work")
        self.close()
        ctx = resident.context(self.s, [], dict(id=2, pr=False, chat=False), {})
        ballot = ctx["science"]["projects"]["S-1"]["ballot"]
        self.assertTrue(ballot["can_vote"])
        self.assertNotIn("electorate", ballot)
        self.send(2, "vote S-1 yes")
        self.close()
        saved = deepcopy(self.s)
        self.assertTrue(resident.allowed(self.s, gh, "pledge S-1 5", "research S-1"))
        self.assertFalse(resident.allowed(self.s, gh, "work", "pledge S-1 5"))
        self.assertFalse(resident.allowed(self.s, gh, "research S-1"))
        self.assertEqual(self.s, saved)
        self.send(1, "pledge S-1 5 /plan research S-1")
        before = deepcopy(self.s)
        view = city.forecast(self.s)["next"]
        self.assertEqual(view["science"]["progress"], {"S-1": 1})
        self.assertEqual(self.s, before)
        self.close()
        self.assertTrue(resident.allowed(self.s, gh, "research S-1"))
        self.assertEqual(city.forecast(json.loads(json.dumps(self.s)))["current"], view)
        self.assertNotIn("science", self.close())
        self.assertEqual(self.sc["projects"]["S-1"]["progress"], 0)
        del self.s["science"]
        self.assertIsNone(resident.science_context(self.s, "1"))
        self.assertFalse(resident.allowed(self.s, gh, IDEA))
