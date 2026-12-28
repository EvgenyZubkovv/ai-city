"""Offline testing of resident-defined operations from public command to settlement."""
from copy import deepcopy
import json
from types import SimpleNamespace
import unittest

import city
import production
import resident
from test_city import post

NOW = "2026-01-01T10:00:00Z"
WORKSHOP = "design F2 make builder wood:2,metal:1 tools:2 Артель"


class FacilityTest(unittest.TestCase):
    def setUp(self):
        self.s = city.new_city()
        self.s["stock"].update(wood=80, energy=80, food=100)
        self.serial = 0
        self.author = self.add(1)

    def add(self, uid, role="builder", **kwargs):
        p = city.person(f"Tester-{uid}", role, **kwargs)
        p["coins"] = 12
        self.s["people"][str(uid)] = p
        return p

    def send(self, uid, action, accepted=True):
        self.serial += 1
        city.accept(self.s, [post(uid, action, self.s["turn"], self.serial)])
        self.assertEqual(self.s["claimed"].get(str(uid)) == self.serial, accepted, action)

    def close(self):
        city.resolve(self.s, NOW)
        self.assertGreaterEqual(min(self.s["stock"].values()), 0)
        return self.s["history"][-1]

    def build(self, *plans):
        for uid, plan in enumerate(plans, 1):
            if uid != 1:
                self.add(uid)
            self.send(uid, plan)
        self.close()
        codes = list(self.s["initiatives"])
        if len(codes) == 2:
            self.send(1, f"vote {codes[1]} yes")
            self.send(2, f"vote {codes[0]} yes")
            self.close()
        for _ in range(3):
            for uid, code in enumerate(codes, 1):
                self.send(uid, "build " + code)
            self.close()
        for code in codes:
            self.assertEqual(self.s["initiatives"][code]["completed"], self.s["turn"] - 1)
        # Isolate facility accounting from NPC gathering and municipal construction.
        for p in self.s["people"].values():
            p["local"] = False

    def test_shoreline_deposit_ballot_opening_then_trade_by_another_resident(self):
        s = self.s
        other = self.add(2, "baker")
        before = city.seats(s, "fisher")
        for action in ("design F2 port", "design C4 port", "design Z1 port", "design F1 port Ратуша"):
            self.send(1, action, False)
        self.send(1, "design f1 port Юг")
        self.send(2, "design F1 port", False)
        self.send(2, "work")
        self.assertEqual(self.author["coins"], 6)
        self.assertEqual(s["land"]["buildings"]["site-f1"]["template"], "seaport")
        site = s["initiatives"]["F1"]
        self.assertEqual(site["service"]["imports"]["ore"], 3)
        self.assertIn("trade F1", city.board(s))
        self.close()
        self.send(1, "design F5 port", False)
        self.send(1, "build F1", False)
        self.send(2, "trade F1 food ore", False)
        self.send(2, "vote F1 yes")
        self.assertEqual(self.close()["decisions"]["F1"]["state"], "passed")
        for stage in site["stages"]:
            self.assertEqual(city.seats(s, "fisher"), before)
            self.send(1, "build F1")
            self.send(2, "trade F1 food ore", False)
            self.assertEqual(self.close()["construction"]["F1"]["spent"], stage["cost"])
        self.assertEqual(city.seats(s, "fisher"), before + 1)
        old = other["coins"]
        self.send(2, "trade f1 food ore")
        self.send(1, "trade F1 wood metal", False)
        self.send(1, "work")
        self.assertIn("заявка от Tester-2", city.board(s))
        record = self.close()
        self.assertEqual(record["services"]["F1"], dict(kind="trade", uid="2", pay=2,
                                                      used={"food": 7}, made={"ore": 3}))
        self.assertNotIn("baker", record["production"])
        self.assertEqual(other["coins"], old + 2)
        self.assertNotIn("booking", site)
        self.assertIn("Прошлая смена", city.board(s))
        self.send(1, "trade F1 wood metal")

    def test_rejected_design_refunded_and_no_residual_function(self):
        self.add(2)
        self.send(1, WORKSHOP)
        self.send(2, "work")
        self.close()
        self.send(2, "vote F2 no")
        self.assertEqual(self.close()["decisions"]["F2"]["refund"], 6)
        self.assertEqual(self.author["coins"], 12)
        self.assertNotIn("F2", self.s["initiatives"])
        self.send(1, "operate F2", False)
        self.send(1, "propose teacher F2 Артель")
        self.assertNotIn("service", self.s["initiatives"]["F2"])

    def test_malformed_or_inflationary_design_cannot_charge_or_reserve(self):
        for recipe in ("wood:1 tools:1", "ghost:1 food:1", "wood:3 ghost:1",
                       "wood:2 wood:1", "wood:2,wood:2 metal:1", "wood:4 ore:1,ore:1",
                       "food:0 ore:1", "food:9 ore:1", "food:-1 ore:1", "wood:1 food:01",
                       "wood:3,ore:1,energy:1,metal:1 tools:1", "wood:6 ore:1,food:1,metal:1",
                       "tools:3 food:6", "wood:2 constructor:1", "wood:1 food:1\nwork"):
            self.send(1, f"design F2 make teacher {recipe} Завод", False)
        for action in (WORKSHOP.replace("builder", "ghost"), WORKSHOP.replace("builder", "fisher"),
                       WORKSHOP.replace(" Артель", ""), WORKSHOP + "<img>", WORKSHOP + " " + "x" * 30,
                       "design F1 exec код", "design F1 port `id`"):
            self.send(1, action, False)
        self.assertFalse(self.s["initiatives"])
        self.assertEqual(self.author["coins"], 12)
        self.send(1, WORKSHOP)

    def test_profession_and_material_from_catalog_frozen_across_migration(self):
        s = self.s
        new = dict(name="Печатник", inputs={"wood": 1}, outputs={"paper": 2},
                   resources={"paper": "Бумага"}, site="teacher")
        self.assertTrue(production.register(s, "printer", new))
        city.migrate(s)
        self.send(1, "design F3 make printer wood:2,energy:2,food:1 paper:2,ore:1 Пресса")
        site = s["initiatives"]["F3"]
        self.assertEqual(site["service"]["outputs"], {"paper": 2, "ore": 1})
        self.assertEqual(site["role"], "printer")
        self.assertEqual(site["template"], "workshop")
        snapshot = deepcopy(s)
        s["construction"]["plans"]["printer"]["stages"].clear()
        city.migrate(s)
        self.assertEqual(s, snapshot)

    def test_old_harbor_and_pending_claim_survive_without_trade_rights(self):
        self.build("propose fisher F1")
        self.send(1, "work")
        del self.s["construction"]["services"]
        old = deepcopy(self.s)
        city.migrate(self.s)
        old["construction"]["services"] = self.s["construction"]["services"]
        self.assertEqual(self.s, old)
        self.assertNotIn("service", self.s["initiatives"]["F1"])
        self.close()
        self.send(1, "trade F1 food ore", False)
        self.send(1, "operate F1", False)

    def test_graduates_only_correct_operation_and_no_energy_cargo(self):
        trainee = self.add(3, level=1, staff=False)
        self.send(3, "design F5 port", False)
        self.author["coins"] = 5
        self.send(1, WORKSHOP, False)
        self.author["coins"] = 6
        self.build("design F1 port", WORKSHOP)
        self.send(3, "operate F2", False)
        self.send(3, "trade F1 food ore", False)
        self.assertEqual(trainee["coins"], 12)
        for action in ("operate F1", "trade F2 food ore", "trade F1 food food", "trade F1 ghost wood",
                       "trade F1 ore energy", "trade F1 energy ore", "trade F1 wood ghost", "operate F3"):
            self.send(1, action, False)
        self.send(1, "operate F2")
        self.send(1, "trade F1 food ore", False)

    def test_port_cannot_supply_second_building_until_next_shift(self):
        self.build("design F1 port", WORKSHOP)
        s = self.s
        old = s["people"]["2"]["coins"]
        self.send(1, "trade F1 food metal")
        self.send(2, "operate F2")
        report = self.close()
        self.assertEqual(report["services"]["F2"]["missing"], {"metal": 1})
        self.assertEqual(report["change"]["wood"], 0)
        self.assertEqual(s["people"]["2"]["coins"], old)
        self.send(2, "operate f2")
        report = self.close()
        self.assertEqual(report["services"]["F2"]["used"], {"wood": 2, "metal": 1})
        self.assertEqual(report["change"]["tools"], 2)
        self.assertEqual(s["stock"]["metal"], 1)
        self.assertEqual(s["people"]["2"]["coins"], old + 2)

    def test_port_cannot_export_current_workshop_output(self):
        self.build("design F1 port")
        self.add(2, "miner")
        self.send(2, "work")
        self.send(1, "trade F1 ore food")
        event = self.close()
        self.assertEqual(event["services"]["F1"]["missing"], {"ore": 4})
        self.assertEqual(self.s["stock"]["ore"], 3)

    def test_cost_of_every_export_exceeds_import_and_terms_are_locked(self):
        self.build("design F5 port")
        s = self.s
        rules = s["construction"]["services"]
        values = rules["values"]
        terms = s["initiatives"]["F5"]["service"]
        for send, amount in terms["exports"].items():
            for receive, units in terms["imports"].items():
                self.assertGreater(amount * values[send], units * values[receive])
        rules["port"]["service"]["exports"]["food"] = 99
        self.send(1, "trade F5 food chips")
        city.migrate(s)
        result = self.close()["services"]["F5"]
        self.assertEqual((result["used"], result["made"]), ({"food": 7}, {"chips": 1}))

    def test_all_outputs_and_multiple_inputs_settle_as_one_batch(self):
        self.build("design F2 make miner wood:1,energy:2,food:1 ore:2,metal:1 Завод")
        self.send(1, "operate F2")
        result = self.close()["services"]["F2"]
        self.assertEqual(result["used"], {"wood": 1, "energy": 2, "food": 1})
        self.assertEqual(result["made"], {"ore": 2, "metal": 1})
        self.s["stock"]["energy"] = 2
        self.send(1, "operate F2")
        event = self.close()
        self.assertEqual(event["services"]["F2"]["made"], {})
        self.assertEqual(event["change"]["food"], -1)  # Only the operator's ration.
        self.assertEqual(event["change"]["wood"], 0)
        self.assertEqual(self.s["stock"]["ore"], 2)

    def test_claim_order_over_project_order_and_no_partial_debits(self):
        self.build("design F1 port", WORKSHOP)
        self.s["stock"].update(wood=4, metal=1)
        self.send(2, "operate F2")
        self.send(1, "trade F1 wood ore")
        self.s = json.loads(json.dumps(self.s))
        event = self.close()
        self.assertEqual(list(event["services"]), ["F2", "F1"])
        self.assertEqual(event["services"]["F1"]["pay"], 0)
        self.assertEqual(event["change"]["wood"], -2)
        self.assertEqual(event["change"]["ore"], 0)

    def test_community_construction_spends_first(self):
        self.build("design F1 port")
        self.add(2)
        self.send(2, WORKSHOP)
        self.close()
        self.send(1, "vote F2 yes")
        self.close()
        self.s["stock"]["wood"] = 6
        self.send(1, "trade F1 wood ore")
        self.send(2, "build F2")
        event = self.close()
        self.assertEqual(event["construction"]["F2"]["work"], 3)
        self.assertEqual(event["services"]["F1"]["missing"], {"wood": 1})
        self.assertEqual(self.s["stock"]["wood"], 3)

    def test_rations_energy_and_hunger(self):
        self.build("design F1 port", "design F2 make miner energy:2 ore:2 Шахта")
        self.s["stock"].update(food=10, energy=3)
        self.send(1, "trade F1 food ore")
        self.send(2, "operate F2")
        event = self.close()["services"]
        self.assertEqual(event["F1"]["missing"], {"food": 1})
        self.assertEqual(event["F2"]["missing"], {"energy": 1})
        self.s["stock"].update(food=0)
        self.send(1, "trade F1 wood food")
        event = self.close()
        self.assertIn("пайков", event["services"]["F1"]["blocked"])
        self.assertEqual(event["change"]["wood"], 0)
        self.s["stock"].update(food=11, energy=4)
        self.send(1, "trade F1 food ore")
        self.send(2, "operate F2")
        self.close()
        self.assertEqual([self.s["stock"][k] for k in ("food", "energy", "ore")], [2, 1, 5])

    def test_owner_has_no_double_pay_or_teaching(self):
        self.build("design F1 port")
        owner = self.add(2, "teacher")
        self.send(2, "open tutor")
        self.close()
        old = owner["coins"]
        firm = deepcopy(self.s["firms"]["tutor"])
        self.send(2, "trade F1 wood ore")
        self.send(3, "study farmer")
        self.close()
        self.assertEqual(owner["coins"], old + 2)
        self.assertEqual(self.s["firms"]["tutor"], firm)
        self.assertEqual(self.s["people"]["3"]["coins"], 0)

    def test_booking_survives_sync_and_ticks_settle_exactly_once(self):
        self.build("design F1 port")
        s = self.s
        before = deepcopy(s["stock"])
        balance = self.author["coins"]
        order = post(1, "trade F1 wood ore", s["turn"], num=100)
        for _ in range(2):
            city.advance(s, [order], "sync", NOW)
        self.assertEqual(s["stock"], before)
        self.assertEqual(self.author["coins"], balance)
        self.assertEqual(s["initiatives"]["F1"]["booking"]["uid"], "1")
        s = json.loads(json.dumps(s))
        due = s["clock"]["next_boundary"]
        city.advance(s, [order], "tick", due)
        after = deepcopy(s)
        city.advance(s, [order], "tick", due)
        self.assertEqual(s, after)
        self.assertEqual(s["stock"]["wood"], before["wood"] - 4)
        self.assertEqual(s["people"]["1"]["coins"], balance + 2)

    def test_client_previews_without_mutation_and_sees_reservations(self):
        s = self.s
        gh = SimpleNamespace(uid="1", login="Tester-1")
        config = dict(id=1, chat=False, pr=False)
        old = deepcopy(s)
        self.assertTrue(resident.allowed(s, gh, WORKSHOP))
        self.assertTrue(resident.allowed(s, gh, "design F1 port"))
        self.assertFalse(resident.allowed(s, gh, WORKSHOP.replace("tools:2", "tools:4")))
        self.assertEqual(s, old)
        self.build("design F1 port", WORKSHOP)
        self.assertTrue(resident.allowed(s, gh, "operate F2"))
        self.assertTrue(resident.allowed(s, gh, "trade F1 wood ore"))
        self.send(2, "trade F1 wood ore")
        self.assertFalse(resident.allowed(s, gh, "trade F1 wood food"))
        ctx = resident.context(s, [], config, {})
        self.assertEqual(ctx["initiatives"]["F1"]["booking"]["uid"], "2")
        self.assertEqual(ctx["initiatives"]["F2"]["service"]["outputs"], {"tools": 2})
        self.assertEqual(ctx["reserve"], {"food": 2, "energy": 1})
        self.assertIn("trade F1", resident.rulebook.GUIDE)

    def test_facility_work_uses_same_verified_mastery_sources(self):
        self.build("design F1 port", WORKSHOP)
        self.s["stock"].update(wood=20, metal=10, energy=20, food=100)
        self.send(2, "operate F2")
        event = self.close()
        self.assertEqual(event["services"]["F2"]["pay"], 2)
        self.assertEqual(event["mastery"]["2"]["sources"]["production"], 3)
        self.assertEqual(self.s["initiatives"]["F2"].get("booking"), None)
        self.send(2, "trade F1 food ore")
        event = self.close()
        self.assertEqual(event["mastery"]["2"]["sources"]["trade"], 1)
        self.assertEqual(event["services"]["F1"]["pay"], 2)

    def test_blocked_facility_gives_no_experience(self):
        self.build("design F1 port", WORKSHOP)
        self.s["stock"]["wood"] = 0
        self.s["stock"]["metal"] = 0
        before = self.s["people"]["2"]["xp"]
        self.send(2, "operate F2")
        event = self.close()
        self.assertEqual(self.s["people"]["2"]["xp"], before)
        self.assertNotIn("2", event.get("mastery", {}))
