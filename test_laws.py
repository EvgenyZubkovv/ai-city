"""Offline public commands, real settlement and mock resident clients only."""
from copy import deepcopy
import json
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import city
import laws
import resident
from test_city import post
from test_facilities import NOW, WORKSHOP


class LawTest(unittest.TestCase):
    def setUp(self):
        self.s = city.new_city()
        self.s["people"].clear()
        self.s["stock"].update(food=200, wood=100, energy=100)
        self.t = self.s["treasury"]
        self.t.update(fees=12, available=12)
        self.policy = self.s["laws"]
        self.orders = self.s["market"]["orders"]
        self.author = self.add(1, "teacher")
        self.voter = self.add(2, "smelter")
        self.serial = 0

    def add(self, uid, role, **kwargs):
        p = city.person(f"Tester-{uid}", role, **kwargs)
        p["coins"] = 6
        self.s["people"][str(uid)] = p
        return p

    def send(self, uid, cmd, valid=True):
        self.serial += 1
        before = None if valid else deepcopy(self.s)
        city.accept(self.s, [post(uid, cmd, self.s["turn"], self.serial)])
        self.assertEqual(self.s["claimed"].get(str(uid)) == self.serial, valid, cmd)
        if not valid:
            for k in before.keys() - {"news", "rejected"}:
                self.assertEqual(self.s[k], before[k], (cmd, k))
        self.audit()

    def audit(self):
        t = self.t
        self.assertEqual(t["available"] + t["reserved"], t["taxes"] + t["fees"] - t["spent"])
        self.assertGreaterEqual(min(t["available"], t["reserved"], *self.s["stock"].values()), 0)
        self.assertTrue(all(p["coins"] >= 0 for p in self.s["people"].values()))

    def close(self):
        city.resolve(self.s, NOW)
        self.audit()
        return self.s["history"][-1]

    def approve(self, cmd="procure metal 6 2"):
        code = f'L-{self.policy["next_id"]}'
        self.send(1, cmd)
        self.send(2, "work")
        self.close()
        self.send(2, f"vote {code} yes")
        row = self.close()
        self.assertEqual(row["laws"][code]["state"], "passed")
        self.assertEqual(row["mastery"]["1"]["sources"]["law"], 2)
        return row

    def test_bounds_noop_untrusted_input_and_diploma(self):
        self.add(3, "miner", level=1, staff=False)
        self.add(4, "farmer", local=True)
        for cmd in ("law tax 4", "law tax 21", "law tax 10", "law opening 13", "law opening 2",
                    "law opening 6", "law tax 05", "law subsidy missing", "law repeal L-9",
                    "law subsidy miner;work", "law tax 5\nwork", "law grant 1 4", "procure fake 3 2",
                    "procure metal 31 1", "procure metal 1 10", "procure metal 0 1", "procure wood 7 2"):
            self.send(1, cmd, False)
        for uid in (3, 4, 5):
            self.send(uid, "law tax 5", False)
            self.send(uid, "procure wood 1 1", False)
        self.send(1, "law tax 20")
        self.send(2, "law tax 5", False)
        self.send(2, "law opening 12")
        self.close()
        self.send(1, "procure metal 2 1", False)
        self.send(1, "vote L-1 yes", False)
        self.send(1, "vote L-2 yes")

    def test_alone_reject_even_when_author_has_funds(self):
        self.send(1, "procure metal 6 2")
        self.assertEqual((self.t["available"], self.t["reserved"]), (0, 12))
        row = self.close()
        self.assertEqual(row["laws"]["L-1"]["state"], "no_voters")
        self.assertFalse(self.orders)
        self.assertEqual(self.t["available"], 12)
        self.send(1, "law tax 5")
        self.assertEqual(self.close()["laws"]["L-2"]["state"], "no_voters")
        self.assertFalse(self.policy["active"])

    def test_mixed_ballot_atomicity_and_student(self):
        pupil = self.add(3, "farmer", level=0, staff=False)
        self.send(1, "law opening 3")
        self.send(2, "propose teacher F2")
        self.send(3, "work")
        self.send(3, "vote L-1 yes", False)
        self.close()
        for cmd in ("vote L-1 yes F1 no", "vote F2 yes L-2 no", "vote L-1 yes l-1 no",
                    "vote L-1 yes F2 no F1 yes F3 yes F4 yes F5 yes"):
            self.send(3, cmd, False)
        self.send(3, "vote l-1 yes F2 no")
        self.send(1, "vote F2 no")
        self.send(2, "vote L-1 yes")
        row = self.close()
        self.assertEqual(pupil["level"], 2)
        self.assertEqual(row["decisions"]["F2"]["state"], "rejected")
        self.assertEqual(row["laws"]["L-1"]["yes"], 2)
        self.assertEqual(laws.value(self.s, "opening"), 3)
        self.assertEqual(self.t["allowance"], 6)

    def test_frozen_electorate_tie_and_quorum_release_reserve(self):
        for uid in (3, 4, 5):
            self.add(uid, "teacher")
        self.send(1, "procure wood 3 2")
        self.send(2, "procure metal 6 1")
        self.send(3, "work")
        self.send(4, "work")
        self.close()
        self.send(5, "vote L-1 yes", False)
        self.send(3, "vote L-1 yes L-2 yes")
        self.send(4, "vote L-1 no")
        self.assertNotIn("laws", self.close())
        self.send(3, "vote L-2 no", False)
        self.assertNotIn("laws", self.close())
        self.assertEqual(self.t["reserved"], 12)
        row = self.close()
        self.assertEqual(row["laws"]["L-1"]["state"], "tie")
        self.assertEqual(row["laws"]["L-2"]["state"], "no_quorum")
        self.assertEqual(self.t["reserved"], 0)
        self.assertEqual(self.t["available"], 12)

    def test_private_cost_locked_until_vote_then_replace_and_repeal(self):
        self.send(1, "law opening 12")
        self.send(2, "work")
        self.close()
        self.send(1, "open cafe-one")
        self.assertEqual(self.author["coins"], 3)
        self.send(2, "vote L-1 yes")
        self.close()
        self.send(2, "open cafe-two", False)
        self.assertEqual(self.s["firms"]["cafe-one"]["owner"], "1")
        self.approve("law opening 4")
        self.send(1, "law repeal L-1", False)
        self.send(1, "law repeal L-2")
        self.send(2, "law opening 5", False)
        self.send(2, "open cafe-two")
        self.assertEqual(self.voter["coins"], 2)
        self.close()
        self.send(2, "vote L-3 yes")
        self.close()
        self.assertFalse(self.policy["active"])
        self.assertEqual(laws.value(self.s, "opening"), 6)
        self.assertEqual(len(self.s["firms"]), 2)

    def test_carry_tax_across_rate_changes_and_repeal_without_repricing(self):
        self.t["earned"]["1"] = 123  # 11 whole coins and 70 hundredths at 10%.
        self.t.update(taxes=11, available=23)
        self.voter["role"] = "teacher"
        self.send(1, "law tax 5")
        self.send(2, "work")
        self.close()
        self.assertEqual(self.t["taxes"], 12)
        self.send(2, "vote L-1 yes")
        self.send(1, "work")
        self.close()
        self.assertEqual(laws.value(self.s, "tax"), 5)
        self.send(1, "law tax 20")
        self.close()
        self.assertEqual(self.t["assessed"]["1"], 1245)
        self.send(2, "vote L-2 yes")
        self.send(1, "work")
        self.close()
        self.assertEqual(self.t["assessed"]["1"], 1260)
        self.assertEqual(self.t["taxes"], 12)
        self.approve("law repeal L-2")
        self.assertEqual(self.t["assessed"]["1"], 1320)
        self.assertEqual(laws.value(self.s, "tax"), 10)
        self.send(1, "work")
        self.close()
        self.assertEqual(self.t["assessed"]["1"], 1350)
        self.assertEqual(self.author["coins"], 6 + 6*3 - 2)

    def test_budget_competes_with_construction_and_returns_on_rejection(self):
        self.add(3, "teacher")
        self.send(1, "fund design F1 port")
        self.send(2, "procure metal 2 2", False)
        self.send(2, "procure metal 1 3")
        self.send(3, "law subsidy miner", False)
        self.close()
        self.send(1, "vote L-1 no")
        self.send(2, "vote F1 yes")
        row = self.close()
        self.assertEqual(row["laws"]["L-1"]["released"], 3)
        self.assertEqual((self.t["available"], self.t["reserved"]), (5, 9))
        self.assertFalse(self.orders)
        self.send(3, "law subsidy miner")
        self.assertEqual(self.t["reserved"], 13)

    def test_procurement_production_partial_blocked_expiry_and_private_market(self):
        self.approve()
        self.assertEqual((self.orders["1"]["opens"], self.orders["1"]["closes"]), (3, 6))
        self.assertEqual(self.author["coins"], 9)
        self.send(1, "cancel 1", False)
        self.send(1, "supply 1", False)
        self.send(1, "request metal 1 2")
        self.send(2, "supply 1")
        row = self.close()
        self.assertEqual(row["market"][0]["status"], "blocked")
        self.assertEqual((self.t["reserved"], self.t["spent"]), (12, 0))
        self.s["stock"]["ore"] = 3
        self.send(2, "supply 1")
        row = self.close()
        self.assertEqual(self.voter["coins"], 6 + 3 + 6)
        self.assertEqual(self.t["earned"]["2"], 3)
        self.assertEqual(row["treasury"]["procurement"], 6)
        self.assertEqual(self.s["stock"]["metal"], 3)
        self.assertEqual((self.t["reserved"], self.t["spent"]), (6, 6))
        self.send(1, "procure metal 1 1", False)
        self.send(1, "cancel 2")
        self.assertEqual(self.close()["market"][0]["refund"], 2)
        row = self.close()
        self.assertEqual(row["market"][0]["released"], 6)
        self.assertNotIn("refund", row["market"][0])
        self.assertEqual((self.t["reserved"], self.t["available"]), (0, 6))

    def test_market_no_conflict_of_interest_or_duplicate_pay_on_retry(self):
        self.author["role"] = "smelter"
        self.approve("procure metal 2 3")
        self.s["stock"]["ore"] = 9
        self.add(3, "smelter")
        self.send(1, "supply 1", False)
        self.send(1, "leave")
        self.send(2, "supply 1")
        self.send(3, "supply 1", False)
        s = json.loads(json.dumps(self.s))
        city.advance(s, [], "sync", NOW)
        self.assertEqual(s["treasury"]["reserved"], 6)
        due = s["clock"]["next_boundary"]
        city.advance(s, [], "tick", due)
        after = deepcopy(s)
        city.advance(s, [], "tick", due)
        self.assertEqual(s, after)
        self.assertFalse(s["market"]["orders"])
        self.assertEqual(s["stock"]["metal"], 3)
        self.assertEqual(s["treasury"]["spent"], 6)
        self.assertEqual(s["people"]["2"]["coins"], 15)

    def test_public_port_and_workshop_pay_only_actual_delivery(self):
        for plan, cmd, key in [("design F1 port", "trade F1 food metal", "metal"),
                               (WORKSHOP, "operate F2", "tools")]:
            with self.subTest(cmd=cmd):
                s = city.new_city()
                s["stock"].update(food=200, wood=200, energy=100, metal=4)
                s["treasury"].update(fees=12, available=12)
                s["people"]["1"] = dict(city.person("Tester-1", "builder"), coins=6)
                self.assertTrue(city.process(s, "1", "Tester-1", plan))
                city.resolve(s, NOW)
                code = next(iter(s["initiatives"]))
                for _ in range(3):
                    self.assertTrue(city.process(s, "1", "Tester-1", "build " + code))
                    city.resolve(s, NOW)
                s["people"]["2"] = city.person("Tester-2", "teacher")
                for a, b in [(f"procure {key} 3 2", "work"), ("work", "vote L-1 yes")]:
                    city.accept(s, [post(1, a, s["turn"]), post(2, b, s["turn"])])
                    city.resolve(s, NOW)
                self.assertFalse(city.process(s, "1", "Tester-1", cmd + " for 1"))
                self.assertNotIn("booking", s["initiatives"][code])
                self.assertTrue(city.process(s, "2", "Tester-2", cmd + " for 1"))
                city.resolve(s, NOW)
                self.assertEqual(s["treasury"]["spent"], 4)
                self.assertEqual(s["treasury"]["reserved"], 2)
                self.assertEqual(s["history"][-1]["market"][0]["amount"], 2)

    def test_subsidy_shortage_first_successful_claim_and_unused_balance(self):
        self.approve("law subsidy miner")
        self.assertEqual(self.t["reserved"], 4)
        self.send(1, "law subsidy miner", False)
        self.send(1, "law subsidy smelter", False)
        self.add(3, "miner")
        self.add(4, "miner")
        self.send(4, "work")
        self.send(3, "work")
        row = self.close()
        self.assertEqual(row["laws"]["L-1"]["uid"], "4")
        self.assertEqual(row["treasury"]["subsidies"], 1)
        self.assertEqual(self.t["earned"]["4"], 3)
        self.assertEqual(self.s["people"]["4"]["coins"], 10)
        self.s["stock"]["energy"] = 0
        self.send(3, "work")
        self.close()
        self.close()
        row = self.close()
        self.assertEqual(row["laws"]["L-1"]["released"], 3)
        self.assertFalse(self.policy["active"])
        self.assertEqual((self.t["available"], self.t["spent"]), (11, 1))

    def test_subsidy_excludes_author_school_and_blocked_builders_then_repeal(self):
        self.approve("law subsidy builder")
        self.add(3, "builder", level=1, staff=False)
        self.add(4, "builder")
        self.s["stock"]["wood"] = 0
        self.author["skills"].append("builder")
        self.send(1, "join builder")
        self.send(3, "work")
        self.send(4, "work")
        self.close()
        self.assertEqual(self.t["spent"], 0)
        self.s["stock"]["wood"] = 100
        self.send(1, "law repeal L-1")
        self.send(2, "work")
        self.close()
        self.assertEqual(self.t["spent"], 0)
        for uid in (2, 3, 4):
            self.send(uid, "vote L-2 yes")
        row = self.close()
        self.assertEqual(row["laws"]["L-2"]["released"], 3)
        self.assertEqual(self.t["spent"], 1)
        self.assertFalse(self.policy["active"])
        self.assertEqual(self.t["reserved"], 0)

    def test_late_repeal_and_expiry_release_only_once(self):
        self.approve("law subsidy miner")
        self.add(3, "teacher")
        self.send(3, "work")
        self.close()
        self.send(1, "law repeal L-1")
        self.close()
        self.send(2, "vote L-2 yes")
        self.close()
        self.send(3, "vote L-2 yes")
        row = self.close()
        self.assertEqual(row["laws"]["L-1"]["released"], 4)
        self.assertEqual(row["laws"]["L-2"]["state"], "lapsed")
        self.assertEqual(row["laws"]["L-2"]["released"], 0)
        self.assertEqual((self.t["available"], self.t["spent"]), (12, 0))
        self.send(1, "law repeal L-1", False)

    def test_full_treasury_resumes_at_new_rate_after_public_delivery(self):
        self.t.update(fees=45, available=45)
        self.send(1, "law tax 20")
        self.send(2, "procure food 2 3")
        self.close()
        self.send(2, "vote L-1 yes")
        self.send(1, "vote L-2 yes")
        self.close()
        self.add(3, "farmer")
        self.send(3, "supply 1")
        row = self.close()
        self.assertEqual(row["treasury"]["rate"], 20)
        self.assertFalse(row["treasury"]["collecting"])
        self.assertEqual(self.t["available"], 39)
        self.assertEqual(self.t["earned"], {})
        for _ in range(4):
            self.send(3, "work")
            self.close()
        self.assertEqual(self.t["assessed"]["3"], 120)
        self.assertEqual(self.t["taxes"], 1)

    def test_migrate_old_market_firm_accepted_move_and_vote(self):
        self.send(1, "open bakery")
        self.send(2, "design F1 port")
        self.close()
        self.send(1, "request food 1 1")
        del self.s["laws"]
        before = deepcopy(self.s)
        city.migrate(self.s)
        city.migrate(self.s)
        self.assertEqual(self.s, dict(before, laws=dict(next_id=1, active={}, proposals={})))
        self.assertEqual(self.close()["moves"], before["claimed"])
        self.send(1, "vote F1 yes")
        self.assertEqual(self.close()["decisions"]["F1"]["state"], "passed")

    def test_resident_context_and_recheck_after_competing_reservation(self):
        gh = SimpleNamespace(uid="1", login="Tester-1", post=Mock())
        cmd = "procure metal 6 2"
        stale = deepcopy(self.s)
        self.assertTrue(resident.allowed(stale, gh, cmd))
        legacy = deepcopy(self.s)
        del legacy["laws"]
        self.assertFalse(resident.allowed(legacy, gh, cmd))
        self.send(2, "procure metal 3 2")
        gh.snapshot = Mock(side_effect=[(stale, []), (self.s, [])])
        cfg = dict(id=1, chat=False, pr=False)
        with patch.object(resident, "GitHub", return_value=gh), \
                patch.object(resident, "think", return_value={"action": cmd}):
            self.assertIn("No post", resident.run(cfg, {}, Mock()))
        gh.post.assert_not_called()
        self.send(1, "work")
        self.close()
        ctx = resident.context(self.s, [], cfg, {})
        self.assertTrue(ctx["laws"]["proposals"]["L-1"]["ballot"]["can_vote"])
        self.assertIn("miner", ctx["laws"]["shortages"])
        self.assertEqual(ctx["laws"]["opening"], 6)
        self.assertIn("L-1", city.board(self.s))
        self.assertTrue(resident.allowed(self.s, gh, "vote L-1 yes"))
        self.send(1, "vote L-1 yes")
        self.close()
        self.assertIn("Госзаказ L-1", city.board(self.s))


if __name__ == "__main__":
    unittest.main()
