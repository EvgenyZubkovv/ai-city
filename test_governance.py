"""City hall from public comment to settlement. No live accounts or network."""
from copy import deepcopy
from datetime import timedelta
import json
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import city
import resident
from test_city import post
from test_facilities import NOW


class GovernmentTest(unittest.TestCase):
    def setUp(self):
        self.s = city.new_city()
        self.s["people"].clear()
        self.s["stock"].update(food=400, wood=120, energy=200)
        self.g = self.s["governance"]
        self.first = self.add(1)
        self.other = self.add(2)
        self.serial = 0

    def add(self, uid, role="teacher", **kwargs):
        p = dict(city.person("Tester-" + str(uid), role, **kwargs), coins=12)
        self.s["people"][str(uid)] = p
        return p

    def send(self, uid, cmd, valid=True, login=None):
        self.serial += 1
        before = None if valid else deepcopy(self.s)
        c = post(uid, cmd, self.s["turn"], self.serial)
        if login:
            c["user"]["login"] = login
        city.accept(self.s, [c])
        self.assertEqual(self.s["claimed"].get(str(uid)) == self.serial, valid, cmd)
        if not valid:
            for k in before.keys() - {"news", "rejected"}:
                self.assertEqual(before[k], self.s[k], (cmd, k))

    def close(self):
        city.resolve(self.s, NOW)
        return self.s["history"][-1].get("governance", {})

    def nominations(self, program="metal 6"):
        self.send(1, "candidate " + program)
        self.close()
        self.send(2, "work")
        self.close()

    def elect(self, program="metal 6"):
        self.nominations(program)
        self.send(2, "elect E-1 1")
        result = self.close()["election"]
        self.assertEqual(result["winner"], "1")
        return self.g["mayor"]

    def test_two_residents_no_self_vote_and_login_change(self):
        self.nominations()
        e = self.g["election"]
        self.assertEqual((e["opens"], e["closes"], e["electorate"]), (3, 5, ["2"]))
        self.send(1, "elect E-1 1", False)
        self.send(2, "elect E-2 1", False)
        self.send(2, "elect E-1 8", False)
        self.send(2, "elect e-1 1")
        self.send(1, "mayor reserve 3", False)
        result = self.close()["election"]
        self.assertEqual(result["counts"], {"1": 1, "none": 0})
        self.assertEqual(self.s["history"][-1]["mastery"]["1"]["sources"]["elected"], 3)
        m = self.g["mayor"]
        self.assertEqual((m["uid"], m["starts"], m["ends"]), ("1", 4, 45))
        self.send(2, "mayor reserve 3", False, login="Tester-1")
        self.send(1, "mayor reserve 3", login="New-Login")
        self.assertEqual(m["reserve"], 0)
        self.close()
        self.assertEqual((m["login"], m["reserve"]), ("New-Login", 3))
        self.assertIn("Мэр New-Login", city.board(self.s))

    def test_vote_on_third_shift_of_ballot_and_full_week_term(self):
        self.nominations()
        self.close()
        self.close()
        self.send(2, "elect E-1 1")
        self.close()
        m = self.g["mayor"]
        self.assertEqual((m["starts"], m["ends"]), (6, 47))
        self.assertEqual((m["ends"] - m["starts"] + 1) * city.PERIOD, timedelta(days=7))

    def test_already_announced_election_and_term_keep_their_endpoints(self):
        self.nominations()
        self.g["rules"].update(voting=2, term=28)
        self.g["election"]["closes"] = 4
        self.s["construction"]["voting"]["duration"] = 2
        existing = deepcopy(self.g["election"])
        city.migrate(self.s)
        self.assertEqual(self.g["election"], existing)
        self.assertEqual(self.g["rules"]["voting"], 3)
        self.assertEqual(self.s["construction"]["voting"]["duration"], 3)
        self.send(2, "elect E-1 1")
        self.close()
        self.g["rules"]["term"] = 28
        self.g["mayor"]["ends"] = 31
        existing = deepcopy(self.g["mayor"])
        city.migrate(self.s)
        city.migrate(self.s)
        self.assertEqual(self.g["rules"]["term"], 42)
        self.assertEqual(self.g["mayor"], existing)

    def test_unknown_roles_invalid_limits_bots_and_no_solo(self):
        self.add(3, level=0, staff=False)
        self.add(4, local=True)
        for uid in (3, 4, 5):
            self.send(uid, "candidate wood 9", False)
        for cmd in ("candidate unknown 6", "candidate wood 0", "candidate wood -2", "candidate wood 1000000",
                    "candidate wood 5\nwork", "elect E-1 1", "mayor priority F2", "recall E-1"):
            self.send(1, cmd, False)
        city.accept(self.s, [post(2, "candidate food 10", kind="Bot")])
        self.assertFalse(self.s["claimed"])
        self.send(1, "candidate food 20")
        self.close()
        self.send(1, "candidate metal 4", False)
        self.assertEqual(self.close()["election"]["state"], "no_voters")
        self.assertIsNone(self.g["mayor"])
        self.send(2, "candidate wood 10")
        self.assertEqual(self.g["election"]["id"], "E-2")

    def test_freeze_last_four_turns_students_vote_and_keep_lesson(self):
        stale = self.add(3)
        self.send(3, "work")
        for _ in range(4):
            self.close()
        pupil = self.add(4, level=0, staff=False)
        self.send(1, "candidate ore 8")
        self.close()
        self.send(4, "work")
        self.send(2, "elect E-1 1", False)
        self.close()
        self.assertEqual(self.g["election"]["electorate"], ["4"])
        self.send(3, "elect E-1 1", False)
        self.send(2, "candidate food 10", False)
        self.send(4, "elect E-1 1")
        self.close()
        self.assertEqual(stale["last"], 1)
        self.assertEqual(pupil["level"], 2)
        self.assertEqual(self.g["mayor"]["uid"], "1")

    def test_two_candidates_tie_no_arbitrary_winner(self):
        self.send(1, "candidate ore 8")
        self.close()
        self.send(2, "candidate food 12")
        self.close()
        self.send(1, "elect E-1 1", False)
        self.send(1, "elect E-1 2")
        self.close()
        self.send(1, "elect E-1 none", False)
        self.send(2, "elect E-1 1")
        self.assertEqual(self.close()["election"]["state"], "tie")
        self.assertIsNone(self.g["mayor"])

    def test_no_quorum_and_against_all(self):
        self.nominations()
        self.close()
        self.assertNotIn("election", self.close())
        self.assertEqual(self.close()["election"]["state"], "no_quorum")
        self.nominations()
        self.send(2, "elect E-1 1", False)
        self.send(2, "elect E-2 none")
        self.assertEqual(self.close()["election"]["state"], "none")
        self.assertIsNone(self.g["mayor"])

    def test_plurality_is_not_an_absolute_majority(self):
        self.add(3)
        self.add(4)
        self.send(1, "candidate ore 5")
        self.send(2, "candidate food 6")
        self.send(3, "work")
        self.send(4, "work")
        self.close()
        self.close()
        for uid, choice in [(1, "2"), (2, "1"), (3, "1"), (4, "none")]:
            self.send(uid, "elect E-1 " + choice)
        self.assertEqual(self.close()["election"]["state"], "no_majority")
        self.assertIsNone(self.g["mayor"])

    def test_departure_before_vote_and_no_return_on_same_id(self):
        self.send(1, "candidate metal 3")
        self.close()
        self.send(1, "leave")
        self.assertEqual(self.close()["election"]["state"], "no_candidates")
        self.add(1)
        self.add(3)
        self.send(1, "candidate metal 3")
        self.send(2, "candidate ore 5")
        self.send(3, "work")
        self.close()
        self.close()
        self.send(3, "elect E-2 1")
        self.send(1, "leave")
        self.close()
        self.send(1, "join teacher")
        self.send(2, "elect E-2 1", False)
        self.assertNotIn("election", self.close())
        self.assertIsNone(self.close()["election"]["winner"])
        self.assertIsNone(self.g["mayor"])

    def test_term_limit_outcome_and_new_nomination(self):
        self.elect()
        self.send(1, "mayor reserve 7", False)
        self.send(1, "mayor reserve 6")
        self.close()
        for _ in range(40):
            self.send(1, "work")
            self.close()
        self.s["stock"]["metal"] = 6
        self.send(1, "mayor reserve 0", False)
        self.send(2, "candidate food 8", False)
        m = self.close()["term"]
        self.assertEqual((m["reason"], m["finished"], m["achieved"]), ("expired", 45, True))
        self.assertIsNone(self.g["mayor"])
        self.send(1, "mayor reserve 3", False)
        self.send(2, "candidate food 8")

    def test_inactivity_counts_only_full_shifts_in_office(self):
        self.elect()
        for _ in range(3):
            self.close()
            self.assertTrue(self.g["mayor"])
        self.send(1, "work")
        self.close()
        for _ in range(3):
            self.close()
        self.assertEqual(self.close()["term"]["reason"], "inactive")
        self.assertIsNone(self.g["mayor"])

    def test_recall_needs_time_to_act_before_expiry(self):
        m = self.elect("energy 9")
        self.send(1, "mayor reserve 1", False)
        while self.s["turn"] < m["ends"] - 4:
            self.send(1, "work")
            self.close()
        self.assertTrue(resident.civic_context(self.s, "2")["can_recall"])
        self.assertFalse(resident.civic_context(self.s, "1")["can_recall"])
        self.send(1, "work")
        self.close()
        self.assertFalse(resident.civic_context(self.s, "2")["can_recall"])
        self.assertNotIn("`recall E-1`", city.board(self.s))
        self.send(2, "recall E-1", False)

    def test_resignation_or_departure_cancels_pending_recall(self):
        self.elect()
        self.send(2, "recall E-1")
        self.send(1, "mayor resign")
        result = self.close()
        self.assertEqual(result["term"]["reason"], "resigned")
        self.assertEqual(result["recall"]["state"], "lapsed")
        self.nominations()
        self.send(2, "elect E-2 1")
        self.close()
        self.send(2, "recall E-1", False)
        self.send(1, "leave")
        self.assertEqual(self.close()["term"]["reason"], "departed")
        self.assertIsNone(self.g["mayor"])

    def test_recall_mixed_ballot_atomicity_and_same_turn_directive(self):
        self.elect()
        self.send(1, "recall E-1", False)
        self.send(2, "recall E-1")
        self.send(1, "law tax 5")
        self.close()
        self.send(1, "vote R-1 no", False)
        self.send(2, "vote R-1 yes L-2 yes", False)
        self.send(2, "vote L-1 yes R-1 no r-1 yes", False)
        self.send(2, "vote R-1 yes L-1 yes")
        self.send(1, "mayor reserve 4")
        events = self.close()
        self.assertEqual(events["term"]["reason"], "recalled")
        self.assertEqual(events["recall"]["state"], "passed")
        self.assertEqual(self.s["laws"]["active"]["tax"]["value"], 5)
        self.assertNotIn("reserve", events)
        self.assertIsNone(self.g["mayor"])
        self.send(1, "mayor reserve 5", False)

    def test_recall_requires_majority_of_electorate(self):
        self.elect()
        self.add(3)
        self.send(3, "work")
        self.send(2, "recall E-1")
        self.send(1, "work")
        self.close()
        self.send(2, "vote R-1 yes")
        self.close()
        self.assertNotIn("recall", self.close())
        self.assertEqual(self.close()["recall"]["state"], "minority")
        self.assertTrue(self.g["mayor"])
        self.send(2, "recall E-1")
        self.send(1, "work")
        self.close()
        self.send(2, "vote R-1 yes", False)
        self.send(2, "vote R-2 yes")

    def test_priority_applies_next_shift_only_to_approved_non_owned_site(self):
        self.elect()
        self.add(3)
        self.send(1, "propose teacher F1")
        self.send(2, "propose teacher F2")
        self.send(3, "propose teacher F3")
        self.close()
        self.send(1, "mayor priority F2", False)
        self.send(1, "vote F2 yes F3 yes")
        self.send(2, "vote F1 yes F3 yes")
        self.send(3, "vote F1 yes F2 yes")
        self.close()
        self.send(1, "mayor priority F1", False)
        self.send(1, "mayor priority F4", False)
        self.send(1, "mayor priority F3")
        self.assertFalse(self.g["mayor"]["priority"])
        self.close()
        self.s["stock"]["wood"] = 3
        self.send(2, "build F2")
        self.send(3, "build F3")
        self.close()
        works = self.s["history"][-1]["construction"]
        self.assertTrue(works["F3"]["priority"])
        self.assertEqual(works["F3"]["work"], 1)
        self.assertEqual(works["F2"]["work"], 0)
        self.assertEqual(self.s["stock"]["wood"], 0)
        self.send(1, "mayor priority off")
        self.close()
        self.assertEqual(self.g["mayor"]["priority"], "")
        self.assertEqual(self.s["treasury"]["spent"], 0)

    def test_finished_project_cannot_capture_priority_or_displace_live_project(self):
        m = self.elect()
        self.add(3, role="builder")
        self.send(2, "propose teacher F1")
        self.send(3, "propose teacher F2")
        self.send(1, "work")
        self.close()
        self.send(1, "vote F1 yes F2 yes")
        self.send(2, "vote F2 yes")
        self.send(3, "vote F1 yes")
        self.close()
        self.send(1, "mayor priority F1")
        for _ in range(2):
            self.send(3, "build F2")
            self.close()
        self.send(1, "mayor priority F2")
        self.send(3, "build F2")
        self.close()
        self.assertTrue(self.s["initiatives"]["F2"]["completed"])
        self.assertEqual(m["priority"], "F1")
        self.send(1, "mayor priority F2", False)
        for _ in range(3):
            self.send(1, "work")
            self.send(3, "build F1")
            self.close()
        self.assertEqual(m["priority"], "")
        self.assertEqual(self.s["history"][-1]["governance"]["election_id"], "E-1")

    def test_port_reserve_protects_only_exports_no_double_count_of_food_floor(self):
        self.elect("food 50")
        self.send(1, "mayor reserve 31", False)
        self.send(1, "mayor reserve 8")
        self.send(2, "design F1 port")
        self.close()
        self.send(1, "vote F1 yes")
        self.close()
        self.other.update(role="builder", skills=["builder"])
        for _ in range(3):
            self.send(1, "work")
            self.send(2, "build F1")
            self.close()
        treasury = self.s["treasury"]
        treasury["available"] += 4
        treasury["fees"] += 4
        self.send(1, "procure metal 2 2")
        self.close()
        self.send(2, "vote L-1 yes")
        self.close()
        self.assertEqual(treasury["reserved"], 4)
        self.s["stock"]["food"] = 16  # 2 consumed, 7 exported would leave only 7.
        self.send(2, "trade F1 food metal for 1")
        self.send(1, "work")
        self.close()
        row = self.s["history"][-1]["services"]["F1"]
        self.assertEqual((row["protected"], row["pay"], self.s["stock"]["food"]), (8, 0, 14))
        self.assertEqual(self.s["history"][-1]["market"][0]["paid"], 0)
        self.assertEqual((treasury["reserved"], treasury["spent"]), (4, 0))
        self.s["stock"]["food"] = 17
        self.send(2, "trade F1 food metal for 1")
        self.send(1, "mayor reserve 0")
        self.close()
        self.assertEqual(self.s["stock"]["food"], 8)
        self.assertEqual(self.s["stock"]["metal"], 2)
        self.assertEqual((treasury["reserved"], treasury["spent"]), (0, 4))
        self.assertEqual(self.g["mayor"]["reserve"], 0)

    def test_sync_migration_and_retry_never_elect_twice(self):
        self.send(1, "request food 1 1")
        self.send(2, "open bakery")
        del self.s["governance"]
        old = deepcopy(self.s)
        city.migrate(self.s)
        city.migrate(self.s)
        self.assertEqual(self.s, dict(old, governance=self.s["governance"]))
        self.assertEqual(self.s["claimed"], old["claimed"])
        self.close()
        self.nominations()
        self.send(2, "elect E-1 1")
        s = json.loads(json.dumps(self.s))
        city.advance(s, [], "sync", NOW)
        self.assertIsNone(s["governance"]["mayor"])
        city.advance(s, [], "tick", "2026-01-04T18:17:00Z")
        after = deepcopy(s)
        city.advance(s, [], "tick", "2026-01-04T18:27:00Z")
        self.assertEqual(s, after)
        self.assertEqual(s["governance"]["mayor"]["starts"], s["turn"])
        self.assertEqual(s["history"][-1]["moves"], {"2": self.serial})

    def test_agent_rechecks_after_election_changes(self):
        cfg = dict(id=2, chat=False, pr=False)
        gh = SimpleNamespace(uid="2", login="Tester-2", post=Mock())
        previous = deepcopy(self.s)
        del previous["governance"]
        self.assertFalse(resident.allowed(previous, gh, "candidate metal 6"))
        self.nominations()
        cmd = "elect E-1 1"
        stale = deepcopy(self.s)
        self.assertTrue(resident.allowed(stale, gh, cmd))
        ctx = resident.context(self.s, [], cfg, {})["governance"]
        self.assertTrue(ctx["election"]["can_elect"])
        self.assertNotIn("votes", ctx["election"])
        self.send(1, "leave")
        gh.snapshot = Mock(side_effect=[(stale, []), (self.s, [])])
        with patch.object(resident, "GitHub", return_value=gh), \
                patch.object(resident, "think", return_value={"action": cmd}):
            self.assertIn("No post", resident.run(cfg, {}, Mock()))
        gh.post.assert_not_called()


if __name__ == "__main__":
    unittest.main()
