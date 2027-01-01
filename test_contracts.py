"""Adversarial and cooperative moves from fictional GitHub accounts, without networking."""
from copy import deepcopy
import json
import unittest

import city
from security import guard
import test_society as core


class ContractTest(unittest.TestCase):
    send = core.SocietyTest.send
    close = core.SocietyTest.close

    def setUp(self):
        core.SocietyTest.setUp(self)
        self.data = self.s["contracts"]
        self.people = self.s["people"]
        self.stock = self.s["stock"]
        self.stock.update(quartz=10, ore=8)
        self.send(2, "propose producer F2")
        self.close()
        self.reject(1, "commission F2 chips 1 2 6")
        self.send(1, "vote F2 yes")
        self.send(3, "vote F2 yes")
        self.close()
        self.close()
        self.close()
        self.site = self.s["initiatives"]["F2"]
        self.assertEqual(self.site["ballot"]["state"], "passed")

    def reject(self, uid, action):
        self.num += 1
        before = deepcopy(self.s)
        city.accept(self.s, [core.post(uid, action, self.s["turn"], self.num)])
        for k in ("people", "firms", "labor", "treasury", "claimed", "stock", "contracts", "initiatives"):
            self.assertEqual(self.s[k], before[k], (action, k))

    def signed(self, source="chipmaker", lot="chips 1 8"):
        self.send(2, f"commission F2 {lot} 6")
        self.close()
        self.send(1, "sign D-1 " + source)
        self.close()
        return self.data["orders"]["D-1"]

    def ready(self):
        self.people["1"]["skills"].append("chipmaker")
        self.people["2"]["skills"].append("refiner")
        self.signed()
        self.send(1, "suborder D-1 silicon 2 2")
        self.close()
        self.send(2, "sign D-2 refiner")
        self.close()

    def plant(self, plot, service):
        self.s["initiatives"][plot] = dict(deepcopy(self.site), service=service, completed=1, progress=9)

    def test_migration_preserves_receipts_and_prior_market(self):
        self.send(1, "request chips 1 5 /life rest /say all Привет")
        self.send(2, "work /plan work")
        s = self.s
        del s["contracts"]
        s["rules"]["id"] = "22.0-0000000000000000"
        old = deepcopy(s)
        city.migrate(s)
        for key in ("people", "market", "labor", "claimed", "history", "stock", "treasury", "life", "planning",
                    "initiatives", "firms", "mastery", "governance"):
            self.assertEqual(s[key], old[key], key)
        self.assertEqual(s["rules"]["updates"]["releases"][0]["editions"], ["24.0", "23.0"])
        stable = deepcopy(s)
        city.migrate(s)
        self.assertEqual(stable, s)
        self.assertEqual(self.close()["moves"], old["claimed"])
        self.assertIn("1", s["market"]["orders"])

    def test_only_approved_unpaid_materials_and_own_wallet(self):
        cmd = "commission F2 chips 1 8 6"
        for bad in ("F3 chips 1 2 6", "F2 chips 2 2 6", "F2 chips 1 0 6", "F2 chips 1 1 99",
                    "F2 energy 1 1 6", "F2 food 1 1 6", "F2 unknown 1 1 6", "F2 chips 1 2 6 to 999"):
            self.reject(1, "commission " + bad)
        for suffix in (" to 1", " as other", " to unknown", " as other to 2"):
            self.reject(1, cmd + suffix)
        self.people["1"]["coins"] = 7
        self.reject(1, cmd)
        self.people["1"]["coins"] = 8
        self.send(1, cmd)
        self.assertEqual(self.people["1"]["coins"], 0)
        self.reject(3, cmd)
        self.reject(2, "sign D-1 chipmaker")
        self.close()
        self.reject(1, "sign D-1 chipmaker")
        self.reject(3, "sign D-1 smelter")
        self.send(1, "withdraw D-1")
        self.reject(2, "sign D-1 chipmaker")
        self.close()
        self.assertEqual(self.people["1"]["coins"], 8)
        self.site["progress"] = 1
        self.reject(2, "commission F2 wood 3 2 6")
        self.send(2, "commission F2 wood 2 2 6")

    def test_expired_invitation_returns_entire_deposit(self):
        start = self.people["2"]["coins"]
        self.send(2, "commission F2 wood 5 2 6")
        for _ in range(4):
            self.close()
        self.assertEqual(self.people["2"]["coins"], start)
        self.assertEqual(self.data["archive"][0]["reason"], "unclaimed")
        self.assertFalse(self.data["reputation"])

    def test_firm_owners_double_booking_and_exit(self):
        self.send(1, "open yard")
        self.send(2, "open sun")
        self.close()
        self.reject(4, "commission F2 chips 1 1 6 as sun")
        self.send(2, "commission F2 chips 1 8 12 to yard as sun")
        self.send(3, "commission F2 metal 2 2 6 to 1")
        self.close()
        self.reject(1, "sign D-1 chipmaker")
        self.reject(4, "sign D-1 chipmaker as yard")
        self.send(1, "sign D-1 chipmaker as yard")
        self.close()
        self.reject(1, "sign D-2 smelter")
        self.reject(4, "sign D-2 smelter")
        self.reject(2, "withdraw D-1")
        self.send(1, "close")
        self.close()
        self.assertEqual(self.data["archive"][0]["reason"], "default")
        self.assertEqual(self.data["archive"][0]["refund"], 8)
        self.reject(1, "sign D-2 smelter")

    def test_concurrent_signers_single_supplier_and_no_double_claim(self):
        self.send(2, "commission F2 wood 3 1 6")
        self.close()
        a, b = [core.post(u, "sign D-1 forester", self.s["turn"], 200 + u) for u in (1, 3)]
        city.accept(self.s, [b, a, a, b])
        self.assertEqual(self.data["orders"]["D-1"]["supplier"], "1")
        self.assertEqual(self.s["claimed"], {"1": 201})
        self.close()
        self.reject(3, "deliver D-1")
        self.reject(1, "deliver D-1")
        self.people["1"]["skills"].append("forester")
        self.send(1, "deliver D-1")
        self.reject(2, "dispute D-1")
        event = self.close()
        self.assertEqual(event["contracts"]["deliveries"]["D-1"]["paid"], 3)
        self.assertNotIn("market", event)
        self.assertEqual(self.data["stores"], {"F2": {"wood": 3}})
        self.assertEqual(self.data["reputation"]["1"]["filled"], 1)
        self.assertEqual(self.people["1"]["role"], "builder")
        self.reject(1, "deliver D-1")
        self.reject(2, "commission F2 wood 3 1 6")

    def test_subcontract_and_project_are_separate_from_free_stock(self):
        self.ready()
        self.send(2, "deliver D-2")
        first = self.close()
        self.assertEqual(first["contracts"]["deliveries"]["D-2"]["paid"], 2)
        self.assertEqual(self.stock["silicon"], 0)
        self.send(1, "deliver D-1 /plan deliver D-1")
        self.send(2, "deliver D-2")
        before = deepcopy(self.s)
        views = city.forecast(self.s)
        self.assertEqual(before, self.s)
        self.assertEqual(views["current"]["stores"], {"D-1": {"silicon": 2}})
        self.assertEqual(views["next"]["stores"], {"F2": {"chips": 1}})
        second = self.close()
        self.assertEqual(second["contracts"]["deliveries"]["D-1"]["paid"], 0)
        self.assertEqual(second["production"]["chipmaker"]["missing"], {"silicon": 1})
        self.assertEqual(self.data["stores"], views["current"]["stores"])
        self.send(1, "deliver D-1")
        event = self.close()
        self.assertEqual(self.stock["chips"], 0)
        self.assertEqual(event["contracts"]["used"], {"D-1": {"silicon": 2}})
        self.assertEqual(event["contracts"]["deliveries"]["D-1"]["paid"], 8)
        self.assertEqual(self.data["stores"], {"F2": {"chips": 1}})
        needs = self.s["society"]["plans"]["needs"]["sites"]["F2"]
        self.assertNotIn("chips", needs["missing"])
        self.assertEqual(needs["reserved"], {"chips": 1})
        self.assertNotIn("chips", self.close()["equipment"])
        self.site["progress"] = 6
        self.stock["metal"] = 0
        self.send(1, "build F2")
        self.assertEqual(self.close()["construction"]["F2"]["missing"], {"metal": 2})
        self.assertEqual(self.data["stores"], {"F2": {"chips": 1}})
        self.stock["metal"] = 2
        self.send(1, "build F2")
        last = self.close()
        self.assertEqual(last["construction"]["F2"]["reserved"], {"chips": 1})
        self.assertEqual(last["construction"]["F2"]["spent"]["chips"], 1)
        self.assertFalse(self.data["stores"] or self.data["orders"])
        self.assertTrue(self.site["completed"])

    def test_other_project_and_municipal_equipment_cannot_spend_the_reserved_chip(self):
        self.people["1"]["skills"].append("chipmaker")
        self.stock["silicon"] = 2
        self.signed()
        self.send(1, "deliver D-1")
        self.close()
        self.s["initiatives"]["F3"] = dict(deepcopy(self.site), progress=6)
        self.send(1, "build F3")
        row = self.close()
        self.assertEqual(row["construction"]["F3"]["missing"], {"chips": 1})
        self.assertNotIn("chips", row["equipment"])
        self.assertEqual(self.data["stores"], {"F2": {"chips": 1}})

    def test_build_uses_old_stock_while_incoming_lot_is_paid_and_released_exactly_once(self):
        self.people["1"]["skills"].append("chipmaker")
        self.stock.update(silicon=2, chips=4)
        item = self.signed()
        self.site["progress"] = 6
        self.send(1, "deliver D-1")
        self.send(3, "build F2")
        before = self.stock["chips"]
        row = self.close()
        self.assertEqual(item["paid"], 8)
        self.assertEqual(row["construction"]["F2"]["spent"]["chips"], 1)
        self.assertEqual(row["contracts"]["released"], {"F2": {"chips": 1}})
        self.assertFalse(row["contracts"]["used"])
        self.assertEqual(self.stock["chips"], before - row["equipment"].get("chips", 0))
        self.assertFalse(self.data["orders"] or self.data["stores"])

    def test_partially_used_wood_stays_on_site_until_the_next_stage(self):
        self.people["3"] = city.person("Tester-3", "forester")
        self.send(2, "commission F2 wood 5 1 6")
        self.close()
        self.send(3, "sign D-1 forester")
        self.close()
        self.send(3, "deliver D-1")
        self.close()
        self.assertEqual(self.data["stores"]["F2"]["wood"], 5)
        self.send(1, "build F2")
        first = self.close()
        self.assertEqual(first["contracts"]["used"]["F2"]["wood"], 3)
        self.assertEqual(self.data["stores"]["F2"]["wood"], 2)
        self.send(1, "build F2")
        second = self.close()
        self.assertEqual(second["contracts"]["used"]["F2"]["wood"], 2)
        self.assertFalse(self.data["stores"])

    def test_limits_and_release_when_project_expires(self):
        self.ready()
        self.reject(1, "suborder D-1 chips 1 1")
        self.reject(1, "suborder D-1 energy 1 1")
        self.reject(1, "suborder D-1 silicon 1 1")
        self.reject(1, "suborder D-1 metal 2 1")
        self.reject(3, "suborder D-1 metal 1 1")
        self.send(2, "deliver D-2")
        self.site["last"] = self.s["turn"] - self.site["idle"]
        self.close()
        self.assertNotIn("F2", self.s["initiatives"])
        self.assertEqual(self.stock["silicon"], 1)
        self.assertEqual([o["refund"] for o in self.data["archive"]], [8, 2])
        self.assertFalse(self.data["orders"] or self.data["stores"])
        self.assertEqual(self.data["reputation"]["2"]["neutral"], 1)

    def test_multilevel_receipts_survive_serialization_and_repeated_sync(self):
        self.send(2, "commission F2 chips 1 7 12")
        self.close()
        self.send(1, "sign D-1 chipmaker")
        self.close()
        self.send(1, "suborder D-1 silicon 2 2")
        self.close()
        self.send(4, "sign D-2 refiner")
        self.close()
        self.reject(4, "suborder D-2 quartz 5 1")
        self.send(4, "suborder D-2 quartz 2 1")
        self.close()
        self.send(3, "sign D-3 miner")
        self.close()
        self.send(3, "deliver D-3")
        restored = json.loads(json.dumps(self.s, sort_keys=True))
        city.migrate(restored)
        guard.contracts(restored)
        city.resolve(restored, core.NOW)
        self.assertEqual(restored["contracts"]["stores"], {"D-2": {"quartz": 2}})
        self.assertEqual(restored["contracts"]["archive"][-1]["paid"], 2)

    def test_mutual_dispute_is_neutral_and_keeps_paid_goods(self):
        self.people["1"]["skills"].append("forester")
        item = self.signed("forester", "wood 5 2")
        self.send(1, "deliver D-1")
        self.close()
        self.assertEqual(item["remaining"], 2)
        self.send(2, "dispute D-1")
        self.reject(1, "settle D-1")
        self.close()
        self.reject(2, "settle D-1")
        self.reject(3, "settle D-1")
        self.send(1, "settle D-1")
        self.close()
        self.assertEqual((item["paid"], item["refund"], item["reason"]), (6, 4, "mutual"))
        self.assertEqual(self.data["stores"]["F2"]["wood"], 3)
        self.assertEqual(self.data["reputation"]["1"]["neutral"], 1)

    def test_no_response_to_dispute_keeps_deadline_and_default_cooldown(self):
        item = self.signed()
        self.send(1, "dispute D-1")
        self.close()
        while self.s["turn"] <= item["closes"]:
            self.close()
        self.assertEqual(item["reason"], "default")
        self.assertEqual(self.data["reputation"]["1"]["pause_until"], item["closes"] + 3)
        self.assertEqual(item["refund"], 8)

    def test_real_shortage_on_deadline_releases_funds_without_default(self):
        self.people["1"]["skills"].append("chipmaker")
        item = self.signed()
        while self.s["turn"] < item["closes"]:
            self.close()
        self.send(1, "deliver D-1")
        self.close()
        self.assertEqual((item["reason"], item["paid"], item["refund"]), ("blocked", 0, 8))
        self.assertEqual(self.data["reputation"]["1"]["default"], 0)

    def test_booking_honored_when_customer_leaves(self):
        self.people["1"]["skills"].append("forester")
        item = self.signed("forester", "wood 5 1")
        self.send(1, "deliver D-1")
        self.send(2, "leave")
        self.close()
        self.assertEqual((item["paid"], item["forfeit"], item["refund"]), (3, 2, 0))

    def test_port_booking_only_once_and_no_normal_salary(self):
        self.plant("F1", self.s["construction"]["services"]["port"]["service"])
        item = self.signed("trade F1 wood chips")
        self.reject(1, "suborder D-1 wood 4 1")
        before = self.people["1"]["coins"]
        self.send(1, "deliver D-1")
        self.reject(3, "trade F1 wood chips")
        row = self.close()
        self.assertEqual(self.people["1"]["coins"] - before, 8 + row["services"]["F1"]["pay"])
        self.assertEqual(self.data["stores"], {"F2": {"chips": 1}})
        self.assertEqual(item["reason"], "filled")

    def test_factory_uses_only_its_own_input_credit(self):
        self.plant("F4", dict(kind="make", inputs={"silicon": 1}, outputs={"chips": 1}, pay=2))
        self.people["2"]["skills"].append("refiner")
        self.signed("operate F4")
        self.send(1, "suborder D-1 silicon 1 1")
        self.close()
        self.send(2, "sign D-2 refiner")
        self.close()
        self.send(2, "deliver D-2")
        self.close()
        self.assertEqual(self.stock["silicon"], 0)
        self.send(1, "deliver D-1")
        row = self.close()
        self.assertEqual(row["services"]["F4"]["reserved"], {"silicon": 1})
        self.assertEqual(self.data["stores"], {"F2": {"chips": 1}})

    def test_independent_snapshot_guard_rejects_bad_escrow_and_orphan_goods(self):
        item = self.signed()
        guard.contracts(self.s)
        item["escrow"] += 1
        with self.assertRaises(ValueError):
            guard.contracts(self.s)
        item["escrow"] -= 1
        self.data["stores"]["F7"] = {"chips": 2}
        with self.assertRaises(ValueError):
            guard.contracts(self.s)
        self.data["stores"] = {"F2": {"food": 1}}
        with self.assertRaises(ValueError):
            guard.contracts(self.s)
