"""Local public works tests. No GitHub, model, task manager or live snapshot."""
from copy import deepcopy
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import city
import climate
import construction
import land
import resident
from test_city import post

NOW = "2026-01-01T10:00:00Z"


class ConstructionTest(unittest.TestCase):
    def setUp(self):
        self.s = city.new_city()
        self.s["stock"].update(wood=60, energy=80, food=100)
        self.n = 0

    def add(self, uid, role="builder", coins=12, **kwargs):
        p = city.person(f"Tester-{uid}", role, **kwargs)
        p["coins"] = coins
        self.s["people"][str(uid)] = p
        return p

    def send(self, uid, command, accepted=True):
        self.n += 1
        city.accept(self.s, [post(uid, command, self.s["turn"], num=self.n)])
        self.assertEqual(self.s["claimed"].get(str(uid)) == self.n, accepted, command)

    def close(self):
        city.resolve(self.s, NOW)
        self.assertGreaterEqual(min(self.s["stock"].values()), 0)
        return self.s["history"][-1].get("construction", {})

    def isolate(self):
        for p in self.s["people"].values():
            p["local"] = False

    def test_migration_preserves_claims_firm_and_catalog_and_repeats_cleanly(self):
        s = self.s
        self.add(1, "baker")
        self.send(1, "open bakery C4")
        self.send(2, "join builder")
        for code in land.project_sites():
            del s["land"]["plots"][code]
        del s["construction"], s["initiatives"]
        old = deepcopy(s)
        city.migrate(s)
        for k in old.keys() - {"land"}:
            self.assertEqual(old[k], s[k], k)
        self.assertEqual(old["land"]["buildings"], s["land"]["buildings"])
        self.assertLessEqual(old["land"]["plots"].items(), s["land"]["plots"].items())
        self.assertEqual(land.free_plots(old), land.free_plots(s))
        self.assertEqual(s["construction"]["sites"]["F1"], "coast")
        before = json.dumps(s)
        city.migrate(s)
        self.assertEqual(before, json.dumps(s))

    def test_project_in_parallel_with_municipal_queue_and_new_hire(self):
        s = self.s
        p = self.add(1)
        self.send(2, "join fisher")  # Last original vacancy.
        self.send(1, "propose fisher f1 Южный порт")
        self.send(1, "build F1", False)
        site = s["initiatives"]["F1"]
        self.assertEqual((site["login"], site["name"], p["coins"]), ("Tester-1", "Южный порт", 6))
        self.assertEqual(s["land"]["buildings"]["site-f1"]["level"], 0)
        self.assertIn("Южный порт", city.board(s))
        self.close()
        self.assertEqual(s["progress"], 3)
        self.assertEqual(p["coins"], 6)
        self.send(2, "vote F1 yes")
        self.close()
        for n in range(3):
            self.assertEqual(city.seats(s, "fisher"), 0)
            self.send(1, "build f1")
            event = self.close()["F1"]
            self.assertEqual(event["work"], 3)
            self.assertEqual(event["spent"], site["stages"][n]["cost"])
            self.assertEqual(site["progress"], 3 * (n + 1))
        self.assertEqual(s["progress"], 18)
        self.assertEqual((site["completed"], p["coins"]), (5, 15))
        self.assertEqual(site["contributors"], {"1": 9})
        self.assertEqual(s["land"]["buildings"]["site-f1"]["level"], 1)
        self.assertEqual(city.seats(s, "fisher"), 1)
        for _ in range(2):
            city.migrate(s)
            self.assertEqual(city.seats(s, "fisher"), 1)
        self.send(1, "build F1", False)
        self.send(3, "join fisher")
        self.assertTrue(s["people"]["3"]["staff"])
        self.assertEqual(city.seats(s, "fisher"), 0)

    def test_invalid_claims_never_charge_or_consume_a_move(self):
        p = self.add(1)
        self.send(2, "propose farmer F2", False)
        self.add(3, level=1, staff=False)
        self.send(3, "propose farmer F2", False)
        self.add(4, coins=5)
        self.send(4, "propose farmer F2", False)
        for cmd in ("propose fisher F2", "propose ghost F2", "propose farmer C4",
                    "propose teacher D5", "propose teacher C1", "propose teacher Z99",
                    "propose farmer F2 РАТУША", "propose baker F2 <svg>",
                    "propose farmer F2 " + "x" * 33, "propose farmer F2 hello\nwork",
                    "build F1", "build F2 20", "open bakery F2"):
            self.send(1, cmd, False)
        self.assertFalse(self.s["initiatives"])
        self.assertEqual(p["coins"], 12)
        self.send(1, "propose farmer F2 Весна")
        self.send(3, "build F2", False)
        self.close()
        self.send(1, "propose farmer F3", False)
        self.assertEqual(p["coins"], 6)
        self.send(1, "work")

    def test_contested_plot_and_duplicate_title(self):
        a, b = self.add(1), self.add(2)
        city.accept(self.s, [post(2, "propose farmer F3 Сад", num=3),
                             post(1, "propose engineer F3 Парк", num=1)])
        self.assertEqual((a["coins"], b["coins"]), (6, 12))
        self.assertEqual(self.s["claimed"], {"1": 1})
        self.n = 3
        self.send(2, "propose engineer F2 ПАРК", False)
        self.send(2, "propose engineer F2 Север")
        self.assertEqual(self.s["initiatives"]["F3"]["role"], "engineer")
        self.assertEqual(len(land.free_plots(self.s)), 6)

    def test_helpers_share_one_stage_and_get_only_actual_pay(self):
        self.isolate()
        self.add(1)
        a, b = self.add(2, "teacher"), self.add(3, staff=False)
        self.send(1, "propose chipmaker F2")
        self.send(2, "build F2", False)
        self.close()
        self.send(2, "build F2")
        self.assertEqual(self.close()["F2"]["spent"], {"wood": 3, "energy": 1})
        self.assertEqual(self.s["stock"]["wood"], 57)
        self.send(3, "build F2")
        self.send(1, "build F2")
        self.send(2, "build F2", False)
        self.assertEqual(self.close()["F2"], {"work": 2, "spent": {}})
        self.assertEqual(self.s["stock"]["wood"], 57)
        self.assertEqual(self.s["initiatives"]["F2"]["contributors"], {"2": 1, "3": 1, "1": 1})
        self.assertEqual((a["coins"], b["coins"]), (13, 13))

    def test_city_priority_and_partial_supply(self):
        self.add(1)
        self.send(1, "propose engineer F3")
        self.close()
        # The municipal builder uses the only available wood.
        self.s["stock"]["wood"] = 3
        self.s["people"]["n2"]["local"] = False
        self.send(1, "build F3")
        result = self.close()["F3"]
        self.assertIn("древесина", result["blocked"])
        self.assertEqual(result["spent"], {})
        self.assertEqual(self.s["stock"]["wood"], 0)
        self.assertEqual(self.s["initiatives"]["F3"]["progress"], 0)
        self.assertEqual(self.s["progress"], 6)

    def test_first_claim_on_materials_wins_even_with_reverse_people_order(self):
        self.isolate()
        self.add(1)
        self.add(2)
        self.send(1, "propose farmer F2")
        self.send(2, "propose farmer F3")
        self.close()
        self.send(1, "vote F3 yes")
        self.send(2, "vote F2 yes")
        self.close()
        self.s["stock"]["wood"] = 3
        self.send(2, "build F3")
        self.send(1, "build F2")
        reports = self.close()
        self.assertEqual(reports["F3"]["work"], 3)
        self.assertIn("blocked", reports["F2"])
        self.assertEqual(self.s["stock"]["wood"], 0)

    def test_shortage_hunger_and_new_output_held_until_next_shift(self):
        self.isolate()
        self.add(1)
        self.add(2, "toolsmith")
        self.send(1, "propose chipmaker F2")
        self.close()
        for _ in range(2):
            self.send(1, "build F2")
            self.close()
        stock = self.s["stock"]
        stock.update(food=0, metal=5, tools=2)
        self.send(1, "build F2")
        self.assertIn("пайков", self.close()["F2"]["blocked"])
        self.assertEqual((stock["metal"], stock["tools"]), (5, 2))
        stock.update(food=10, tools=0)
        self.send(1, "build F2")
        self.send(2, "work")
        report = self.close()["F2"]
        self.assertIn("инструменты", report["blocked"])
        self.assertEqual((stock["metal"], stock["tools"]), (3, 2))
        self.assertEqual(self.s["people"]["1"]["coins"], 12)
        self.send(1, "build F2")
        self.assertTrue(self.close()["F2"]["completed"])
        self.assertEqual((stock["metal"], stock["tools"]), (0, 0))

    def test_founder_can_help_without_double_pay_or_firm_address(self):
        p = self.add(1, "engineer")
        self.send(1, "open tech C4")
        self.close()
        firm = deepcopy(self.s["firms"]["tech"])
        self.send(1, "propose engineer F2")
        self.assertEqual(self.s["news"][0]["plot"], "F2")
        self.close()
        self.send(1, "build F2")
        self.assertEqual(self.s["news"][0]["plot"], "F2")
        self.close()
        self.assertEqual(self.s["firms"]["tech"], firm)
        self.assertEqual(self.s["news"][0]["plot"], "F2")
        self.assertEqual(p["coins"], 6)

    def test_expiry_counts_idle_turns_after_last_progress_and_releases_site(self):
        self.add(1)
        self.send(1, "propose teacher F4")
        self.close()
        self.close()
        self.send(1, "build F4")
        self.close()
        self.send(1, "leave")
        self.close()
        for _ in range(construction.IDLE_LIMIT - 2):
            self.close()
        self.assertIn("F4", self.s["initiatives"])
        self.assertTrue(self.close()["F4"]["expired"])
        self.assertNotIn("site-f4", self.s["land"]["buildings"])
        self.add(2)
        self.send(2, "propose teacher F4")
        self.assertEqual(self.s["initiatives"]["F4"]["progress"], 0)

    def test_resident_craft_and_civic_ownership_survive_departure(self):
        self.send(1, "create herbalist Травник wood food")
        self.close()
        self.send(1, "work")
        self.close()
        self.send(1, "propose herbalist F3 Аптека")
        self.close()
        self.send(1, "leave")
        self.add(2)
        for _ in range(3):
            self.send(2, "build F3")
            self.close()
        self.assertEqual(self.s["limits"]["herbalist"], 2)
        self.assertIn("Аптека", city.board(self.s))
        self.assertEqual(self.s["initiatives"]["F3"]["login"], "Tester-1")
        for _ in range(construction.IDLE_LIMIT + 1):
            self.close()
        self.assertIn("F3", self.s["initiatives"])

    def test_published_site_cannot_be_reassigned_by_changing_plan(self):
        self.add(1)
        self.send(1, "propose engineer F2")
        plan = deepcopy(land.CATALOG)
        plan["plots"]["F2"]["zone"] = "business"
        with patch.object(land, "CATALOG", plan), self.assertRaises(ValueError):
            city.migrate(deepcopy(self.s))
        saved = deepcopy(self.s["initiatives"])
        with patch.object(construction, "WORK", 8):
            city.migrate(self.s)
        self.assertEqual(saved, self.s["initiatives"])

    def test_client_validates_on_a_copy_and_observes_pending_labor(self):
        self.add(1)
        self.add(2)
        gh = SimpleNamespace(uid="1", login="Tester-1")
        cfg = {"id": 1, "pr": False, "chat": False}
        before = deepcopy(self.s)
        self.assertTrue(resident.allowed(self.s, gh, "propose engineer F3"))
        self.assertFalse(resident.allowed(self.s, gh, "propose fisher F3"))
        self.assertEqual(self.s, before)
        self.send(1, "propose engineer F3")
        self.close()
        info = resident.context(self.s, [], cfg, {})
        self.assertNotIn("F3", info["free_sites"])
        self.assertIn("F1", info["free_sites"])
        self.assertEqual(info["initiatives"]["F3"]["needed"], {"wood": 3, "energy": 1})
        self.assertTrue(resident.allowed(self.s, gh, "build F3"))
        self.send(2, "build F3")
        self.assertFalse(resident.allowed(self.s, gh, "build F3"))
        self.assertEqual(resident.context(self.s, [], cfg, {})["initiatives"]["F3"]["remaining"], 0)
        self.assertEqual(self.s["initiatives"]["F3"]["progress"], 0)


class WinterConstructionTests(unittest.TestCase):
    def isolated(self, turn, energy, wood, role="builder", snow=0):
        s = city.new_city()
        s["turn"] = turn
        p = city.person("Tester", role, local=False, level=2, staff=True)
        p.update(action="work", last=turn)
        s["people"] = {"1": p}
        s["stock"].update(food=100, energy=energy, wood=wood, tools=0, chips=0)
        climate.configure(s)
        s["climate"]["snow_depth"] = snow
        return s

    def test_snow_slows_progress_but_not_the_price(self):
        summer = self.isolated(31, 4, 3)
        city.resolve(summer, NOW)
        self.assertEqual(summer["progress"], 3)

        blizzard_without_price = self.isolated(94, 4, 3)
        city.resolve(blizzard_without_price, NOW)
        self.assertEqual(blizzard_without_price["progress"], 0)
        self.assertEqual(blizzard_without_price["stock"]["wood"], 3)
        self.assertEqual(blizzard_without_price["stock"]["energy"], 2)
        self.assertIn("Стройка ждёт припасов", blizzard_without_price["people"]["1"]["detail"])

        blizzard = self.isolated(94, 5, 3)
        city.resolve(blizzard, NOW)
        self.assertEqual(blizzard["progress"], 2)

        # A two-unit toolbox would have been enough for the old cost=2 snow
        # rule; the fixed price now requires the same three units as summer.
        leftover = self.isolated(121, 3, 2, snow=30)
        city.resolve(leftover, NOW)
        self.assertEqual(leftover["progress"], 0)
        self.assertEqual(leftover["stock"]["wood"], 2)

    def test_heating_is_paid_before_construction(self):
        s = self.isolated(94, 4, 3)
        city.resolve(s, NOW)
        report = s["history"][-1]["climate"]
        self.assertEqual((report["heating_need"], report["heating_supplied"]), (1, 1))
        self.assertEqual(report["cold_homes"], 0)
        self.assertEqual(s["progress"], 0)

    def test_tools_and_chips_reduce_cost_without_reducing_progress(self):
        s = self.isolated(31, 4, 4)
        s["stock"].update(tools=1, chips=1)
        city.resolve(s, NOW)
        self.assertEqual(s["progress"], 3)
        self.assertEqual((s["stock"]["tools"], s["stock"]["chips"]), (0, 0))
        self.assertEqual((s["stock"]["wood"], s["stock"]["energy"]), (2, 1))

    def test_project_stage_is_charged_once_and_snow_slows_its_labor(self):
        s = city.new_city()
        p = city.person("Builder", "builder", local=False, level=2, staff=True)
        p.setdefault("coins", 0)
        s["people"] = {"1": p}
        s["stock"].update(food=100, wood=100, energy=100)
        project = construction.design("fisher", "Port")
        project.update(name="Port", role="fisher", author="2", login="Author",
                       opened=1, last=1, progress=0, work=3, idle=12,
                       contributors={}, stage_contributors={})
        s["initiatives"] = {"F1": project}
        s["turn"] = 94
        p.update(action="build F1", last=94)
        climate.configure(s)
        city.resolve(s, NOW)
        self.assertEqual(project["progress"], 2)
        self.assertEqual(s["history"][-1]["construction"]["F1"]["spent"],
                         project["stages"][0]["cost"])
        wood_after_first = s["stock"]["wood"]
        energy_after_first = s["stock"]["energy"]
        p["action"] = "build F1"
        city.resolve(s, NOW)
        self.assertEqual(project["progress"], 3)
        self.assertEqual(s["history"][-1]["construction"]["F1"]["spent"], {})
        self.assertEqual(s["stock"]["wood"], wood_after_first)
        self.assertLessEqual(s["stock"]["energy"], energy_after_first)
