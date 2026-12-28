"""Workplace projections, residential projects and mastery on synthetic city data."""
from copy import deepcopy
from itertools import combinations
from types import SimpleNamespace
import unittest

import city
import land
import resident
import workplaces
from test_city import post


def move(s, uid, cmd, name=None):
    comment = post(uid, cmd, s["turn"], s["turn"] * 100 + uid)
    if name:
        comment["user"]["login"] = name
    city.accept(s, [comment])
    assert s["claimed"].get(str(uid)) == comment["id"], cmd


def settle(s):
    city.resolve(s, "2026-01-01T10:00:00Z")


def project_city():
    s = city.new_city()
    s["stock"].update(food=100, wood=100, energy=100)
    move(s, 1, "join miner", "Rocky")
    move(s, 2, "join builder", "Timber")
    move(s, 3, "join baker", "Brioche")
    settle(s)
    move(s, 1, "work", "Rocky")
    move(s, 2, "work", "Timber")
    move(s, 3, "work", "Brioche")
    settle(s)
    return s


def propose_mine(s):
    move(s, 1, s["workplaces"]["roles"]["miner"]["proposal"], "Rocky")
    settle(s)


def approve_mine(s):
    move(s, 2, "vote F2 yes", "Timber")
    move(s, 3, "vote F2 yes", "Brioche")
    settle(s)


def build_mine(s):
    for _ in range(3):
        if "2" not in s["claimed"]:
            move(s, 2, "build F2", "Timber")
        move(s, 1, "work", "Rocky")
        settle(s)


class WorkplaceTests(unittest.TestCase):
    def test_diamonds_fit_between_plots_without_consuming_land(self):
        s = city.new_city()
        lots = deepcopy(s["land"]["plots"])
        camps = s["workplaces"]["temporary"]
        for camp in camps.values():
            x, y, w = camp["x"], camp["y"], camp["width"]
            for u, v in [(w/2, 0), (-w/2, 0), (0, w/4), (0, -w/4)]:
                self.assertTrue(land.inside(x+u, y+v), camp["name"])
        for a, b in combinations([*lots.values(), *camps.values()], 2):
            distance = abs(a["x"]-b["x"]) + 2 * abs(a["y"]-b["y"])
            self.assertGreaterEqual(2 * distance, a["width"] + b["width"], (a, b))
        move(s, 1, "join miner")
        self.assertEqual(s["land"]["plots"], lots)
        self.assertFalse(camps.keys() & s["land"]["buildings"].keys())
        self.assertEqual(s["limits"]["miner"], 1)
        self.assertEqual(s["news"][0]["site"], "camp-mine")
        self.assertIn("Горный лагерь · временно", next(line for line in city.board(s).splitlines()
                                                       if line.startswith("| Tester-1 |")))
        self.assertFalse(s["firms"] or s["initiatives"])

    def test_three_firsts_one_bonus_for_each_resident_and_shift(self):
        s = city.new_city()
        move(s, 1, "join miner")
        move(s, 2, "join baker")
        settle(s)
        self.assertEqual(s["mastery"]["first_bonus_cap"], 5)
        self.assertEqual(s["history"][-1]["mastery"]["1"]["sources"],
                         dict(production=2, diploma=3, first_product=6, first_achievement=5))
        self.assertEqual([s["people"][uid]["xp"] for uid in ("1", "2")], [16, 13])
        self.assertEqual({k for k, v in s["mastery_firsts"].items() if v["uid"] == "1"},
                         {"diploma:miner", "product:ore", "product:quartz"})
        move(s, 1, "create miller Мельник energy food")
        settle(s)
        self.assertEqual(s["history"][-1]["mastery"]["1"]["sources"]["first_achievement"], 5)
        move(s, 1, "work")
        settle(s)
        self.assertNotIn("first_achievement", s["history"][-1]["mastery"]["1"]["sources"])

    def test_migration_preserves_legacy_xp_titles_claims_and_project(self):
        s = project_city()
        propose_mine(s)
        move(s, 2, "vote F2 yes")
        p = s["people"]["1"]
        p.update(xp=26, mastery_level=2, talent_points=1)
        s["history"][0]["mastery"]["1"]["sources"]["first_achievement"] = 15
        s["history"][0]["mastery"]["1"]["xp"] = 26
        s.pop("workplaces")
        s["mastery"].pop("first_bonus_cap")
        s["initiatives"]["F2"].update(name="Старый проект", template="workshop")
        old = deepcopy(s)
        city.migrate(s)
        for key in ("people", "claimed", "history", "news", "stock", "mastery_firsts",
                    "initiatives", "firms", "treasury", "limits", "recipes"):
            self.assertEqual(s[key], old[key], key)
        self.assertEqual(s["workplaces"]["assignments"]["1"], "camp-mine")
        self.assertEqual(s["workplaces"]["roles"]["miner"]["pending"], ["F2"])
        migrated = deepcopy(s)
        city.migrate(s)
        self.assertEqual(s, migrated)

    def test_resident_builds_by_vote_workers_move_only_on_completion(self):
        s = project_city()
        limits = s["limits"]["miner"]
        coins = s["people"]["1"]["coins"]
        propose_mine(s)
        p = s["initiatives"]["F2"]
        self.assertEqual((p["name"], p["template"], p["ballot"]["state"]), ("Шахта", "mine", "open"))
        self.assertEqual(s["people"]["1"]["coins"], coins - s["construction"]["fee"])
        self.assertNotIn("proposal", s["workplaces"]["roles"]["miner"])
        self.assertEqual(s["workplaces"]["roles"]["baker"]["proposal"], "propose baker F3")
        approve_mine(s)
        self.assertEqual(p["ballot"]["state"], "passed")
        for progress in (3, 6, 9):
            self.assertEqual(s["workplaces"]["assignments"]["1"], "camp-mine")
            self.assertEqual(s["limits"]["miner"], limits)
            move(s, 2, "build F2")
            settle(s)
            self.assertEqual(p["progress"], progress)
        self.assertEqual(s["limits"]["miner"], limits + 1)
        self.assertEqual(s["workplaces"]["assignments"]["1"], "site-f2")
        self.assertEqual(s["workplaces"]["roles"]["miner"]["ready"], ["F2"])
        self.assertIn("Шахта · F2", city.board(s))
        move(s, 1, "work")
        self.assertEqual(s["news"][0]["site"], "site-f2")
        before = s["stock"]["ore"]
        settle(s)
        self.assertEqual(s["stock"]["ore"] - before, 3)
        self.assertEqual(next(x for x in s["news"] if x["uid"] == "1")["site"], "site-f2")

    def test_rejected_project_releases_suggestion_without_relocation(self):
        s = project_city()
        propose_mine(s)
        move(s, 2, "vote F2 no")
        move(s, 3, "vote F2 no")
        settle(s)
        self.assertNotIn("F2", s["initiatives"])
        self.assertEqual(s["workplaces"]["roles"]["miner"]["proposal"], "propose miner F2")
        self.assertEqual(s["workplaces"]["assignments"]["1"], "camp-mine")
        s["construction"]["sites"] = {}
        workplaces.publish(s)
        self.assertNotIn("proposal", s["workplaces"]["roles"]["miner"])

    def test_agent_can_use_suggestion_but_a_race_never_spends_twice(self):
        s = project_city()
        cfg = dict(id=1, chat=False, pr=False, mastery=True)
        before = deepcopy(s)
        payload = resident.context(s, [], cfg, {})
        cmd = payload["workplaces"]["roles"]["miner"]["proposal"]
        self.assertEqual(payload["workplaces"]["assignments"]["1"], "camp-mine")
        self.assertEqual(payload["mastery"]["first_bonus_cap"], 5)
        self.assertIn(cmd.split()[-1], payload["free_sites"])
        gh = SimpleNamespace(uid="1", login="Rocky")
        self.assertTrue(resident.allowed(s, gh, cmd))
        self.assertEqual(before, s)
        move(s, 3, "propose baker F2")
        self.assertFalse(resident.allowed(s, gh, cmd))
        city.accept(s, [post(1, cmd, s["turn"], 302)])
        self.assertNotIn("1", s["claimed"])
        self.assertEqual(s["people"]["1"]["coins"], before["people"]["1"]["coins"])
        self.assertEqual(s["workplaces"]["roles"]["miner"]["proposal"], "propose miner F3")

    def test_shortage_grants_no_product_titles_until_a_successful_batch(self):
        s = city.new_city()
        s["stock"]["energy"] = 0
        for p in s["people"].values():
            p["local"] = False
        move(s, 1, "join miner")
        settle(s)
        self.assertIn("diploma:miner", s["mastery_firsts"])
        self.assertNotIn("product:ore", s["mastery_firsts"])
        self.assertNotIn("product:quartz", s["mastery_firsts"])
        self.assertEqual(s["stock"]["ore"], 0)
        s["stock"]["energy"] = 10
        move(s, 1, "work")
        settle(s)
        self.assertEqual(s["stock"]["ore"], 3)
        self.assertEqual(s["history"][-1]["mastery"]["1"]["sources"]["first_achievement"], 5)
        self.assertEqual(s["mastery_firsts"]["product:quartz"]["turn"], 2)

    def test_private_and_training_assignments_survive_construction(self):
        s = project_city()
        propose_mine(s)
        approve_mine(s)
        build_mine(s)
        s["people"]["1"]["coins"] = 20
        move(s, 1, "open quarry C4")
        move(s, 4, "apply quarry")
        move(s, 5, "study miner")
        self.assertEqual(s["land"]["buildings"]["firm-quarry"]["template"], "mine")
        for uid in ("1", "4"):
            self.assertEqual(s["workplaces"]["assignments"][uid], "firm-quarry")
        self.assertEqual(s["workplaces"]["assignments"]["5"], "teacher")
        settle(s)
        move(s, 1, "close")
        move(s, 5, "work")
        self.assertEqual(s["workplaces"]["assignments"]["4"], "site-f2")
        self.assertEqual(s["workplaces"]["assignments"]["5"], "teacher")
        settle(s)
        self.assertEqual(s["workplaces"]["assignments"]["5"], "site-f2")
        move(s, 4, "leave")
        self.assertNotIn("4", s["workplaces"]["assignments"])

    def test_custom_roles_get_a_workshop_and_keep_their_recipe(self):
        s = city.new_city()
        move(s, 1, "create miller Мельник energy food")
        self.assertEqual(s["workplaces"]["assignments"]["1"], "camp-craft")
        self.assertEqual(s["workplaces"]["roles"]["miller"]["proposal"], "propose miller F2")
        self.assertEqual(s["recipes"]["miller"]["site"], "farmer")
        self.assertEqual(s["construction"]["plans"]["miller"]["template"], "workshop")
        self.assertEqual(s["workplaces"]["roles"]["producer"]["site"], "camp-media")
        self.assertEqual(s["workplaces"]["roles"]["scientist"]["site"], "teacher")

    def test_multiple_buildings_stable_by_completion_and_uid(self):
        s = project_city()
        propose_mine(s)
        approve_mine(s)
        build_mine(s)
        s["initiatives"]["F1"] = dict(deepcopy(s["initiatives"]["F2"]), completed=s["turn"], name="Рудник")
        s["people"]["4"] = city.person("Test", "miner")
        city.migrate(s)
        self.assertEqual(s["workplaces"]["roles"]["miner"]["ready"], ["F2", "F1"])
        self.assertEqual(s["workplaces"]["assignments"]["1"], "site-f2")
        self.assertEqual(s["workplaces"]["assignments"]["4"], "site-f1")
        original = deepcopy(s["workplaces"])
        s["people"] = dict(reversed(list(s["people"].items())))
        city.migrate(s)
        self.assertEqual(s["workplaces"], original)
