"""Synthetic turns only. Check both ends of each transfer and every reserve."""
from copy import deepcopy
import json
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import city
import resident
from test_city import post
from test_clock import legacy, move, DUE, OPENED
from test_facilities import NOW, WORKSHOP


class TreasuryTest(unittest.TestCase):
    def setUp(self):
        self.s = city.new_city()
        self.s["people"].clear()
        self.s["stock"].update(food=100, wood=100, energy=100)
        self.t = self.s["treasury"]
        self.projects = self.s["initiatives"]
        self.author = self.add(1, "builder", 2)
        self.other = self.add(2, "teacher", 6)
        self.n = 0

    def add(self, uid, role, coins=0, **kwargs):
        p = dict(city.person(f"Tester-{uid}", role, **kwargs), coins=coins)
        self.s["people"][str(uid)] = p
        return p

    def capital(self, coins=9):
        # Synthetic opening balance, independent of production in these tests.
        self.t.update(fees=coins, available=coins)

    def send(self, uid, action, accepted=True):
        self.n += 1
        before = deepcopy(self.s) if not accepted else None
        city.accept(self.s, [post(uid, action, self.s["turn"], self.n)])
        self.assertEqual(self.s["claimed"].get(str(uid)) == self.n, accepted, action)
        if not accepted:
            for k in before.keys() - {"news", "rejected"}:
                self.assertEqual(before[k], self.s[k], (action, k))
        self.audit()

    def audit(self):
        t = self.t
        self.assertEqual(t["available"] + t["reserved"], t["fees"] + t["taxes"] - t["spent"])
        held = sum(p["funding"]["budget"] - p["funding"]["paid"] for p in self.projects.values()
                   if "funding" in p and not p.get("completed"))
        self.assertEqual(t["reserved"], held)
        self.assertGreaterEqual(min(t["available"], t["reserved"], t["spent"]), 0)
        self.assertTrue(all(p["coins"] >= 0 for p in self.s["people"].values()))
        self.assertEqual(t["taxes"], sum(max(0, n - 6) // 10 for n in t["earned"].values()))

    def close(self):
        city.resolve(self.s, NOW)
        self.audit()
        return self.s["history"][-1]

    def ballot(self, action="fund design F1 port"):
        self.capital()
        self.send(1, action)
        self.send(2, "work")
        self.close()

    def approve(self):
        self.ballot()
        self.send(2, "vote F1 yes")
        return self.close()

    def test_income_threshold_carry_and_unearned_savings(self):
        self.other["coins"] = 900
        for i in range(1, 21):
            self.send(2, "work")
            row = self.close()["treasury"]
            tax = max(0, 3 * i - 6) // 10
            self.assertEqual(self.other["coins"], 900 + 3*i - tax)
            self.assertEqual(self.t["taxes"], tax)
            self.assertEqual(sum(row["payers"].values()), row["taxes"])
        saved = deepcopy(self.t)
        self.close()
        self.assertEqual(self.t, saved)

    def test_collection_pauses_for_everyone_and_resumes_without_back_tax(self):
        self.assertEqual(self.t["target"], 45)
        self.capital(44)
        for i in range(6):
            self.send(1, "work")
            self.send(2, "work")
            report = self.close()["treasury"]
        # Both cross the threshold together. Do not privilege the first account.
        self.assertEqual(report["payers"], {"1": 1, "2": 1})
        self.assertEqual(self.t["available"], 46)
        assessed = self.t["earned"].copy()
        self.send(1, "fund design F1 port")
        self.send(2, "work")
        self.assertEqual(self.t["available"], 37)
        self.assertFalse(self.close()["treasury"]["collecting"])
        self.send(2, "vote F1 yes")
        self.close()
        for _ in range(2):
            self.send(1, "build F1")
            self.send(2, "work")
            self.assertFalse(self.close()["treasury"]["collecting"])
        self.assertEqual(self.t["earned"], assessed)
        self.send(1, "build F1")
        self.send(2, "work")
        report = self.close()["treasury"]
        self.assertTrue(report["collecting"])
        self.assertEqual(report["taxes"], 0)
        self.assertEqual(self.t["earned"], {"1": 21, "2": 21})
        self.assertEqual(self.t["target"], 36)
        self.assertFalse(self.close()["treasury"]["collecting"])

    def test_firm_dividend_is_not_charged_to_public_payroll(self):
        self.author["coins"] = 8
        self.send(1, "open green")
        self.close()
        self.approve()
        before = self.author["coins"]
        self.send(3, "apply green")
        self.send(1, "build F1")
        row = self.close()
        self.assertEqual(self.author["coins"], before + 4)
        self.assertEqual(row["treasury"]["spent"], 3)
        self.assertEqual(self.t["reserved"], 6)

    def test_dividends_belong_to_owner_even_when_inactive(self):
        self.send(2, "open green")
        self.close()
        for i in range(12):
            self.send(3, "apply green" if not i else "work")
            self.close()
        self.assertEqual(self.t["earned"], {"2": 17, "3": 48})
        self.assertEqual(self.other["coins"], 16)
        self.assertEqual(self.s["people"]["3"]["coins"], 44)
        self.assertEqual(self.s["firms"]["green"]["revenue"], 65)
        self.assertEqual(self.s["firms"]["green"]["dividends"], 13)

    def test_stipends_blocked_batches_and_local_workers(self):
        self.add(4, "teacher", local=True)
        self.add(3, "chipmaker")
        for i in range(6):
            if i < 2:
                self.send(5, "study baker" if i == 0 else "work")
            self.send(3, "work")
            self.close()
        self.assertEqual(self.s["people"]["5"]["coins"], 2)
        self.assertEqual(self.t["earned"], {"4": 18})
        self.assertEqual(self.t["taxes"], 1)

    def test_market_escrow_payout_and_refund_are_tax_neutral(self):
        self.other["coins"] = 80
        seller = self.add(3, "forester")
        self.send(2, "request wood 8 9")
        self.close()
        self.send(3, "supply 1")
        self.assertEqual(self.close()["market"][0]["paid"], 54)
        self.send(2, "cancel 1")
        self.assertEqual(self.close()["market"][0]["refund"], 18)
        self.assertEqual(seller["coins"], 57)
        self.assertEqual(self.t["earned"], {"2": 6, "3": 3})
        self.assertEqual(self.t["taxes"], 0)

    def test_allowance_bound_to_id_across_rename_leave_and_rejoin(self):
        for i in range(5):
            self.send(2, "work")
            self.close()
        self.send(2, "leave")
        self.close()
        comment = post(2, "join teacher", self.s["turn"], 100)
        comment["user"]["login"] = "NewName"
        city.accept(self.s, [comment])
        self.assertEqual(self.close()["treasury"]["payers"], {"2": 1})
        self.assertEqual(self.s["people"]["2"]["coins"], 2)

    def test_ordinary_fee_credited_on_approval_only(self):
        self.send(2, "propose teacher F3")
        self.assertEqual(self.t["fees"], 0)
        row = self.close()
        self.assertEqual(row["decisions"]["F3"]["state"], "solo")
        self.assertEqual(row["treasury"]["fees"], 6)
        self.assertNotIn("funding", self.projects["F3"])
        self.send(1, "build F3")
        self.close()
        self.assertEqual((self.t["available"], self.t["spent"]), (6, 0))

    def test_budget_requires_real_vote_even_if_author_is_alone(self):
        self.capital()
        self.send(1, "fund propose teacher F2")
        row = self.close()
        self.assertEqual(row["decisions"]["F2"]["state"], "no_voters")
        self.assertEqual(row["treasury"]["projects"]["F2"]["released"], 9)
        self.assertEqual((self.author["coins"], self.t["available"]), (2, 9))
        self.assertNotIn("F2", self.projects)

    def test_validate_terms_and_never_partially_reserve(self):
        self.capital(8)
        self.send(1, "fund design F1 port", False)
        self.capital()
        self.add(3, "builder", 1)
        self.add(4, "builder", 30, level=1, staff=False)
        self.add(5, "builder", 30, local=True)
        for uid in (3, 4, 5, 6):
            self.send(uid, "fund propose teacher F2", False)
        for cmd in ("fund design F2 port", "fund build F1", "fund fund design F1 port",
                    "fund propose ghost F2", "fund propose farmer F2 100", "fund work", "fund 9",
                    "fund design F2 make teacher wood:1 chips:8 Цех"):
            self.send(1, cmd, False)
        self.send(1, "fund " + WORKSHOP)
        self.assertEqual(self.projects["F2"]["service"]["outputs"], {"tools": 2})
        self.assertEqual(self.s["construction"]["fee"], 6)

    def test_competing_orders_use_only_free_balance_replay_safe(self):
        self.capital(14)
        commands = [post(2, "fund design F1 port", num=95), post(1, "fund propose teacher F2", num=94)]
        city.accept(self.s, commands)
        self.assertEqual(self.s["claimed"], {"1": 94})
        self.assertEqual((self.t["available"], self.t["reserved"]), (5, 9))
        self.assertEqual(self.other["coins"], 6)
        before = deepcopy(self.s)
        city.migrate(self.s)
        city.accept(self.s, commands)
        self.assertEqual(self.s, before)
        self.n = 95
        self.send(2, "design F1 port")
        self.close()
        self.assertEqual(self.projects["F1"]["ballot"]["deposit"], 6)
        self.assertEqual(self.projects["F2"]["ballot"]["deposit"], 2)

    def test_vote_reserves_then_construction_pays_once_and_port_works(self):
        self.ballot()
        self.assertEqual(self.author["coins"], 0)
        self.assertEqual((self.t["reserved"], self.t["available"]), (9, 0))
        self.assertIn("из казны 9", city.board(self.s))
        self.send(1, "vote F1 yes", False)
        self.send(1, "build F1", False)
        self.send(2, "vote F1 yes")
        self.assertEqual(self.t["fees"], 9)
        row = self.close()
        self.assertEqual(row["decisions"]["F1"]["budget"], 9)
        self.assertEqual(row["treasury"]["fees"], 2)
        self.assertEqual(self.t["available"], 2)
        for i in range(1, 4):
            self.send(1, "build F1")
            row = self.close()
            self.assertEqual(row["construction"]["F1"]["payroll"], 3)
            self.assertEqual(row["treasury"]["spent"], 3)
            self.assertEqual(self.author["coins"], 3*i)
            self.assertEqual(self.t["reserved"], 9 - 3*i)
        self.assertEqual(self.projects["F1"]["funding"], {"paid": 9, "budget": 9})
        self.assertEqual(self.t["target"], 36)
        self.assertEqual((self.t["available"], self.t["spent"]), (2, 9))
        self.send(2, "trade F1 food metal")
        self.assertEqual(self.close()["services"]["F1"]["made"], {"metal": 2})
        self.assertEqual(self.t["spent"], 9)
        self.assertEqual(self.t["earned"]["2"], 8)

    def test_mastery_releases_saved_payroll_and_never_charges_wage_bonus_to_project(self):
        self.approve()
        self.add(3, "builder")
        self.other.update(talents={"back": 20, "coin": 20}, talent_meter={"coin": 750})
        for stage in range(3):
            self.send(2, "build F1")  # One base point and one bonus point.
            self.send(1, "build F1")  # Only one point left in the stage.
            self.send(3, "build F1", False)
            row = self.close()
            self.assertEqual(self.projects["F1"]["progress"], (stage + 1) * 3)
            self.assertEqual(row["construction"]["F1"]["payroll"], 2)
            self.assertEqual(row["treasury"]["spent"], 2)
            if stage == 0:
                self.assertEqual(row["mastery"]["2"]["coins_from_coin_talent"], 1)
        self.assertEqual(row["treasury"]["projects"]["F1"]["released"], 3)
        self.assertEqual((self.t["available"], self.t["spent"], self.t["reserved"]), (5, 6, 0))
        self.assertEqual((self.other["coins"], self.author["coins"]), (16, 3))

    def test_rejection_releases_budget_and_refunds_deposit_without_income(self):
        self.ballot()
        self.send(2, "vote F1 no")
        row = self.close()
        self.assertEqual(row["decisions"]["F1"]["refund"], 2)
        self.assertEqual(row["treasury"]["projects"]["F1"]["released"], 9)
        self.assertNotIn("1", self.t["earned"])
        self.assertEqual(self.author["coins"], 2)
        self.assertEqual((self.t["fees"], self.t["reserved"], self.t["available"]), (9, 0, 9))
        self.send(1, "fund propose fisher F1")
        self.assertEqual(self.projects["F1"]["funding"]["paid"], 0)

    def test_no_quorum_and_departed_author(self):
        self.ballot()
        self.send(1, "leave")
        self.close()
        self.send(1, "join teacher")
        self.assertNotIn("decisions", self.close())
        self.assertEqual(self.t["reserved"], 9)
        row = self.close()
        self.assertEqual(row["decisions"]["F1"]["state"], "no_quorum")
        self.assertEqual(row["decisions"]["F1"]["refund"], 0)
        self.assertEqual(self.s["people"]["1"]["coins"], 3)
        self.assertEqual(self.t["available"], 9)

    def test_partial_stage_two_workers_shortage_and_expiry(self):
        self.approve()
        self.s["stock"]["wood"] = 0
        self.send(1, "build F1")
        self.assertIn("blocked", self.close()["construction"]["F1"])
        self.assertEqual((self.t["reserved"], self.t["spent"]), (9, 0))
        self.s["stock"]["wood"] = 3
        self.send(2, "build F1")
        self.send(1, "build F1")
        self.close()
        self.assertEqual((self.other["coins"], self.author["coins"]), (13, 2))
        self.send(2, "build F1")
        self.s["stock"]["wood"] = 2
        self.close()
        self.assertEqual((self.t["reserved"], self.t["spent"]), (5, 4))
        for _ in range(self.projects["F1"]["idle"]):
            row = self.close()
        self.assertEqual(row["treasury"]["projects"]["F1"]["released"], 5)
        self.assertEqual((self.t["available"], self.t["spent"]), (7, 4))
        self.assertNotIn("F1", self.projects)
        self.close()
        self.assertEqual(self.t["available"], 7)

    def test_parallel_ballots_tie_and_pass_are_independent(self):
        self.capital(18)
        self.send(1, "fund propose farmer F2")
        self.send(2, "fund design F1 port")
        self.send(3, "join teacher")
        self.close()
        self.send(1, "vote F1 yes")
        self.send(2, "vote F2 yes")
        self.send(3, "vote F2 no F1 yes")
        row = self.close()
        self.assertEqual(row["decisions"]["F2"]["state"], "tie")
        self.assertEqual(row["decisions"]["F1"]["state"], "passed")
        self.assertEqual((self.t["available"], self.t["reserved"]), (11, 9))
        self.assertEqual(self.author["coins"], 5)  # 2 returned plus 3 earned while voting.

    def test_old_snapshot_prior_claims_and_first_close_remain_untaxed(self):
        s = legacy()
        del s["treasury"]
        old = deepcopy(s)
        city.advance(s, [], "sync", OPENED)
        self.assertEqual(s["treasury"]["starts"], old["turn"] + 1)
        for k in old:
            self.assertEqual(s[k], old[k])
        city.advance(s, [], "tick", DUE)
        self.assertEqual(s["history"][-1]["moves"], old["claimed"])
        self.assertFalse(s["treasury"]["earned"])
        self.assertEqual(s["treasury"]["taxes"], 0)

    def test_old_project_and_reserved_market_order_survive_migration(self):
        self.send(2, "design F1 port")
        self.close()
        self.send(1, "request wood 1 1")
        self.send(2, "build F1")
        del self.s["treasury"]
        before = deepcopy(self.s)
        city.migrate(self.s)
        city.migrate(self.s)
        self.assertEqual(dict(before, treasury=self.s["treasury"]), self.s)
        city.resolve(self.s, NOW)
        self.assertEqual(self.projects["F1"]["progress"], 1)
        self.assertEqual(self.s["treasury"]["spent"], 0)
        self.assertEqual(self.s["market"]["orders"]["1"]["remaining"], 1)

    def test_restart_long_delay_and_retry_settle_once(self):
        self.approve()
        s = self.s
        at = "2026-01-01T10:12:00Z"
        comment = move(1, "build F1", at, turn=s["turn"], num=500)
        city.advance(s, [comment], "sync", at)
        s = json.loads(json.dumps(s))
        city.advance(s, [comment], "tick", "2026-01-04T18:35:00Z")
        after = deepcopy(s)
        city.advance(s, [comment], "tick", "2026-01-04T18:50:00Z")
        self.assertEqual(s, after)
        self.assertEqual(s["treasury"]["spent"], 3)
        self.assertEqual(s["treasury"]["reserved"], 6)
        self.assertEqual(s["people"]["1"]["coins"], 3)

    def test_client_rechecks_competing_reservation_without_publishing(self):
        self.capital()
        gh = SimpleNamespace(uid="1", login="Tester-1", post=Mock())
        cmd = "fund design F1 port"
        old = deepcopy(self.s)
        self.assertTrue(resident.allowed(old, gh, cmd))
        del old["treasury"]
        self.assertFalse(resident.allowed(old, gh, cmd))
        stale = deepcopy(self.s)
        self.send(2, "fund propose teacher F2")
        gh.snapshot = Mock(side_effect=[(stale, []), (self.s, [])])
        with patch.object(resident, "GitHub", return_value=gh), \
                patch.object(resident, "think", return_value={"action": cmd}) as think:
            result = resident.run(dict(id=1, chat=False, pr=False), {}, Mock())
        self.assertIn("No post", result)
        self.assertEqual(think.call_args.args[1]["treasury"]["available"], 9)
        gh.post.assert_not_called()


if __name__ == "__main__":
    unittest.main()
