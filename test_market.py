"""Offline market tests through the public turn and settlement APIs."""
from copy import deepcopy
import json
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import city
import production
import resident
from test_city import post
from test_clock import legacy, move
from test_facilities import NOW, WORKSHOP


class MarketTest(unittest.TestCase):
    def setUp(self):
        self.s = city.new_city()
        self.s["people"].clear()  # No municipal production to hide a duplicate delivery.
        self.s["stock"].update(wood=60, energy=80, food=100)
        self.buyer = self.add(1, "teacher", coins=30)
        self.worker = self.add(2, "forester")
        self.orders = self.s["market"]["orders"]
        self.serial = 0

    def add(self, uid, role, coins=0, **kwargs):
        p = dict(city.person(f"Tester-{uid}", role, **kwargs), coins=coins)
        self.s["people"][str(uid)] = p
        return p

    def send(self, uid, cmd, valid=True):
        self.serial += 1
        before = deepcopy(self.s) if not valid else None
        city.accept(self.s, [post(uid, cmd, self.s["turn"], self.serial)])
        self.assertEqual(self.s["claimed"].get(str(uid)) == self.serial, valid, cmd)
        if not valid:
            for field in ("news", "rejected"):
                before.pop(field, None)
            self.assertEqual(before, {k: self.s[k] for k in before}, cmd)

    def close(self):
        city.resolve(self.s, NOW)
        return self.s["history"][-1]

    def fund(self, request="wood 8 2"):
        self.send(1, "request " + request)
        self.close()

    def test_partial_then_overdelivery_one_salary_one_deposit(self):
        self.send(1, "request wood 8 2")
        self.assertEqual(self.buyer["coins"], 14)
        self.send(2, "supply 1", False)
        self.close()
        self.assertEqual(self.buyer["coins"], 17)
        self.assertEqual((self.orders["1"]["opens"], self.orders["1"]["closes"]), (2, 5))
        self.send(1, "request food 1 1", False)
        self.send(2, "supply 1")
        self.send(2, "work", False)
        self.send(1, "cancel 1", False)
        self.assertIn("исполнитель Tester-2", city.board(self.s))
        event = self.close()["market"][0]
        self.assertEqual((event["amount"], event["paid"], event["status"]), (6, 12, "partial"))
        self.assertEqual(self.worker["coins"], 15)
        self.assertEqual(self.orders["1"]["remaining"], 2)
        self.assertNotIn("booking", self.orders["1"])
        self.send(2, "supply 1")
        event = self.close()["market"][0]
        self.assertEqual((event["amount"], event["paid"], event["status"]), (2, 4, "filled"))
        self.assertEqual(self.worker["coins"], 22)
        self.assertEqual(self.s["stock"]["wood"], 72)
        self.assertFalse(self.orders)
        self.assertIn("выплата 4 мон.", city.board(self.s))
        self.send(1, "request wood 2 1")
        self.assertIn("2", self.orders)
        self.send(2, "supply 1", False)

    def test_validation_role_budget_and_no_self_dealing(self):
        self.add(3, "farmer", coins=50, staff=False, level=1)
        self.add(4, "farmer", coins=50, local=True)
        for args in ("fake 1 1", "food 31 1", "food 4 9", "food 0 1", "food 1 0",
                     "food 1 10", "food -1 1", "food 1 2.5", "food 02 2", "food 2 1 extra"):
            self.send(1, "request " + args, False)
        for uid in (3, 4, 5):
            self.send(uid, "request food 1 1", False)
        self.worker["coins"] = 30
        self.send(2, "request wood 30 1")
        self.close()
        for uid in (1, 2, 3, 4, 5):
            self.send(uid, "supply 1", False)
        for cmd in ("supply 01", "supply 0", "cancel 2", "cancel 1", "supply 2", "cancel 1 for 2"):
            self.send(1, cmd, False)
        self.send(1, "work")

    def test_earliest_valid_supplier_wins_and_replay_is_inert(self):
        self.add(3, "forester")
        self.fund()
        batch = [post(2, "supply 1", 2, 11), post(3, "supply 1", 2, 10), post(1, "cancel 1", 2, 12)]
        city.accept(self.s, batch)
        original = deepcopy(self.s)
        city.accept(self.s, batch)
        self.assertEqual(self.s, original)
        self.assertEqual(self.s["claimed"], {"3": 10})
        self.assertEqual(self.orders["1"]["booking"]["uid"], "3")
        self.send(2, "work", False)  # Comment id predates this player's rejection.
        self.serial = 12
        self.send(2, "work")
        self.assertEqual(self.close()["market"][0]["supplier"], "3")
        self.assertEqual(self.worker["coins"], 3)

    def test_cancel_partial_refund_and_deferred_payment(self):
        self.fund()
        self.send(2, "supply 1")
        self.close()
        self.send(1, "cancel 1")
        self.send(2, "supply 1", False)
        self.assertEqual(self.buyer["coins"], 17)
        event = self.close()["market"][0]
        self.assertEqual((event["status"], event["refund"]), ("cancelled", 4))
        self.assertEqual(self.buyer["coins"], 24)
        self.assertNotIn("market", self.close())
        self.assertEqual(self.buyer["coins"], 24)

    def test_last_turn_pays_actual_seasonal_yield_then_refunds_balance(self):
        fisher = self.add(3, "fisher", staff=False)
        self.fund("food 5 2")
        for _ in range(3):
            self.assertNotIn("market", self.close())
        self.send(3, "supply 1")
        event = self.close()["market"][0]
        self.assertEqual((event["status"], event["paid"], event["refund"]), ("expired", 2, 8))
        self.assertEqual(fisher["coins"], 3)
        self.assertEqual(self.buyer["coins"], 31)
        self.assertFalse(self.orders)

    def test_inactive_buyer_refunded_with_no_supplier(self):
        self.fund("chips 2 9")
        for _ in range(4):
            row = self.close()
        self.assertEqual(row["market"][0]["refund"], 18)
        self.assertEqual(self.buyer["coins"], 33)
        self.assertFalse(self.orders)

    def test_worker_cannot_claim_another_workshops_goods_on_shortage(self):
        self.add(3, "smelter")
        blocked = self.add(4, "smelter")
        self.fund("metal 3 2")
        self.s["stock"]["ore"] = 3
        self.send(4, "supply 1")
        self.send(3, "work")
        result = self.close()
        self.assertEqual(result["production"]["smelter"]["made"], {"metal": 3})
        self.assertEqual(result["market"][0]["status"], "blocked")
        self.assertEqual(blocked["coins"], 0)
        self.assertEqual(self.orders["1"]["remaining"], 3)
        self.s["stock"]["ore"] = 3
        self.send(4, "supply 1")
        self.close()
        self.assertEqual(blocked["coins"], 9)

    def test_coproduct_not_paid_and_practice_output_not_rounded_up(self):
        miner = self.add(3, "miner", staff=False)
        self.fund("quartz 4 3")
        self.send(3, "supply 1")
        row = self.close()
        self.assertEqual(row["production"]["miner"]["made"], {"ore": 1, "quartz": 1})
        self.assertEqual((row["market"][0]["paid"], miner["coins"]), (3, 4))

    def test_new_material_and_player_recipe_use_catalog_without_special_cases(self):
        production.install(self.s, {
            "glazier": dict(name="Стекольщик", site="engineer", inputs={"energy": 2},
                            outputs={"glass": 3}, resources={"glass": "Стекло"})})
        self.add(3, "glazier")
        self.send(4, "create grower Овощевод glass food")
        self.fund("glass 3 2")
        self.send(3, "supply 1")
        self.assertEqual(self.close()["market"][0]["paid"], 6)
        self.fund("food 4 1")
        self.send(4, "supply 2")
        self.assertEqual(self.close()["market"][0]["paid"], 3)
        self.assertEqual(self.s["stock"]["glass"], 2)

    def test_client_respects_legacy_snapshot_and_individual_budget(self):
        gh = SimpleNamespace(uid="1", login=self.buyer["name"])
        before = deepcopy(self.s)
        self.assertFalse(resident.allowed(self.s, gh, "request wood 4 8"))
        self.assertTrue(resident.allowed(self.s, gh, "request wood 3 8"))
        self.assertEqual(self.s, before)
        del before["market"]
        self.assertFalse(resident.allowed(before, gh, "request wood 3 8"))
        self.assertTrue(resident.allowed(before, gh, "work"))

    def test_firm_dividend_and_salary_do_not_multiply_reward(self):
        self.worker["coins"] = 6
        self.send(2, "open green")
        self.fund()
        self.send(2, "supply 1")
        self.close()
        self.assertEqual(self.worker["coins"], 22)
        self.assertEqual(self.s["firms"]["green"]["revenue"], 10)
        self.assertEqual(self.s["firms"]["green"]["dividends"], 2)

    def test_departure_honours_booking_but_rejoin_cannot_recover_escrow(self):
        self.fund()
        self.send(2, "supply 1")
        self.send(1, "leave")
        self.assertEqual(self.close()["market"][0]["status"], "departed")
        self.assertEqual(self.worker["coins"], 15)
        self.assertFalse(self.orders)
        self.send(1, "join teacher")
        self.close()
        self.assertEqual(self.s["people"]["1"]["coins"], 3)

    def test_departure_before_booking_withdraws_order(self):
        self.fund()
        self.send(1, "leave")
        self.send(2, "supply 1", False)
        self.close()
        self.assertFalse(self.orders)

    def test_port_and_factory_use_actual_report_and_only_one_action(self):
        self.add(1, "builder", coins=30)
        self.add(2, "builder", coins=6)
        self.send(1, "design F1 port")
        self.send(2, WORKSHOP)
        self.close()
        self.send(1, "vote F2 yes")
        self.send(2, "vote F1 yes")
        self.close()
        for _ in range(3):
            self.send(1, "build F1")
            self.send(2, "build F2")
            self.close()
        self.add(3, "teacher", coins=20)
        baker = self.add(4, "baker")
        self.send(3, "request tools 2 4")
        self.fund("metal 1 3")
        for cmd in ("operate F1 for 1", "trade F1 food ore for 2", "operate F2 for 2",
                    "trade F1 metal metal for 2", "trade F1 food metal for 1"):
            self.send(4, cmd, False)
        self.send(4, "trade f1 food metal for 2")
        self.send(3, "trade F1 food metal", False)
        self.send(2, "operate F2 for 1")
        original = deepcopy(self.s)
        city.migrate(self.s)
        self.assertEqual(self.s, original)
        row = self.close()
        self.assertNotIn("baker", row["production"])
        self.assertEqual(baker["coins"], 5)
        self.assertEqual(row["services"]["F1"]["made"], {"metal": 2})
        self.assertEqual(row["market"][0]["status"], "blocked")
        self.assertEqual(row["market"][1]["paid"], 3)
        self.assertEqual(self.s["stock"]["metal"], 2)
        self.send(4, "operate F2 for 1")
        self.assertEqual(self.close()["market"][0]["paid"], 8)
        self.assertEqual(baker["coins"], 15)
        self.assertEqual(self.s["stock"]["tools"], 2)

    def test_legacy_migration_retains_claims_bank_and_history(self):
        state = legacy()
        state.pop("market")
        saved = deepcopy(state)
        city.migrate(state)
        self.assertEqual(state, dict(saved, market=self.s["market"]))
        city.migrate(state)
        self.assertEqual(state, dict(saved, market=self.s["market"]))

    def test_recovery_and_retry_do_not_charge_pay_or_expire_twice(self):
        s = self.s
        s["opened"] = "2026-01-01T01:00:00Z"
        req = [move(1, "request wood 8 2", "2026-01-01T01:05:00Z", 1)]
        for _ in range(2):
            city.advance(s, req, "sync", "2026-01-01T01:07:00Z")
        self.assertEqual(self.buyer["coins"], 14)
        city.advance(s, req, "tick", "2026-01-01T06:17:00Z")
        batch = [move(2, "supply 1", "2026-01-01T06:40:00Z")]
        city.advance(s, batch, "sync", "2026-01-01T06:41:00Z")
        s = json.loads(json.dumps(s))
        city.advance(s, batch, "tick", "2026-01-04T06:47:00Z")
        original = deepcopy(s)
        city.advance(s, batch, "tick", "2026-01-04T07:02:00Z")
        self.assertEqual(s, original)
        self.assertEqual(s["turn"], 3)
        self.assertEqual(s["people"]["2"]["coins"], 15)
        self.assertEqual(s["market"]["orders"]["1"]["remaining"], 2)

    def test_client_rechecks_booking_without_ever_posting(self):
        gh = SimpleNamespace(uid="2", login="Tester-2", post=Mock())
        self.add(3, "forester")
        self.fund()
        self.assertTrue(resident.allowed(self.s, gh, "supply 1"))
        stale = deepcopy(self.s)
        self.send(3, "supply 1")
        self.assertFalse(resident.allowed(self.s, gh, "supply 1"))
        gh.snapshot = Mock(side_effect=[(stale, []), (self.s, [])])
        cfg = dict(id=2, pr=False, chat=False)
        with patch.object(resident, "GitHub", return_value=gh), \
                patch.object(resident, "think", return_value={"action": "supply 1"}) as think:
            result = resident.run(cfg, {}, Mock())
        self.assertEqual(think.call_args.args[1]["market"], stale["market"])
        self.assertIn("No post", result)
        gh.post.assert_not_called()


if __name__ == "__main__":
    unittest.main()
