"""Public project votes, tested only on local snapshots and synthetic comments."""
from copy import deepcopy
import unittest

import city
import construction
from test_city import post

NOW = "2026-01-01T10:00:00Z"


class VotingTest(unittest.TestCase):
    def setUp(self):
        self.s = city.new_city()
        self.projects = self.s["initiatives"]
        self.author = self.add(1)
        self.n = 100

    def add(self, uid, role="builder", last=1):
        p = dict(city.person(f"Tester-{uid}", role), coins=10, last=last)
        self.s["people"][str(uid)] = p
        return p

    def send(self, uid, command, ok=True):
        self.n += 1
        city.accept(self.s, [post(uid, command, self.s["turn"], self.n)])
        self.assertEqual(self.s["claimed"].get(str(uid)) == self.n, ok, command)

    def close(self):
        city.resolve(self.s, NOW)
        return self.s["history"][-1].get("decisions", {})

    def start(self, voters):
        for uid in range(2, 2 + voters):
            self.add(uid, "farmer")
        self.send(1, "propose fisher F1")
        self.close()
        return self.projects["F1"]["ballot"]

    def test_freeze_whole_proposal_shift_and_four_turn_boundary(self):
        self.s["turn"] = 5
        self.s["people"]["n1"]["last"] = 5
        self.add(2, last=2)
        self.add(3, last=1)
        self.send(4, "join baker")
        self.send(1, "propose fisher F1")
        self.send(2, "vote F1 yes", False)
        self.send(5, "study builder")
        self.close()
        b = self.projects["F1"]["ballot"]
        self.assertCountEqual(b["electorate"], ["2", "4", "5"])
        self.assertEqual((b["opens"], b["closes"], b["quorum"]), (6, 8, 2))
        self.send(1, "vote F1 yes", False)
        self.send(3, "vote F1 no", False)
        self.send(6, "join engineer")
        self.send(4, "leave")
        self.close()
        self.send(6, "vote F1 yes", False)
        self.send(2, "vote F1 yes")
        self.assertEqual(self.close(), {})
        self.send(5, "vote F1 yes")
        self.assertEqual(self.close()["F1"]["eligible"], 3)

    def test_no_other_active_resident_can_build_next_turn_without_votes(self):
        self.add(2, last=0)
        b = self.start(0)
        self.assertEqual((b["state"], b["yes"], b["no"], b["eligible"]), ("solo", 0, 0, 0))
        self.assertEqual(self.author["coins"], 4)
        self.send(1, "build F1")
        self.close()
        self.assertEqual(self.projects["F1"]["progress"], 3)

    def test_even_full_turnout_unlocks_only_at_close(self):
        b = self.start(1)
        self.assertEqual(construction.remaining(self.s, "F1"), 0)
        self.send(2, "vote f1 yes")
        before = deepcopy(self.s)
        city.migrate(self.s)
        self.assertEqual(self.s, before)
        self.assertEqual(b["state"], "open")
        self.assertIn("За 1, против 0", city.board(self.s))
        self.send(1, "build F1", False)
        result = self.close()["F1"]
        self.assertEqual((result["state"], result["decided"], result["refund"]), ("passed", 2, 0))
        self.assertNotIn("construction", self.s["history"][-1])
        self.assertEqual(construction.remaining(self.s, "F1"), 3)
        self.send(2, "vote F1 no", False)
        self.send(1, "build F1")

    def test_existing_two_shift_ballot_keeps_deadline_votes_and_claims(self):
        self.s["construction"]["voting"]["duration"] = 2
        b = self.start(2)
        self.send(2, "vote F1 yes")
        previous, claims = deepcopy(b), self.s["claimed"].copy()
        city.migrate(self.s)
        city.migrate(self.s)
        self.assertEqual(self.projects["F1"]["ballot"], previous)
        self.assertEqual(self.s["claimed"], claims)
        self.assertEqual(self.s["construction"]["voting"]["duration"], 3)
        self.assertEqual(self.close(), {})
        self.assertEqual(self.close()["F1"]["decided"], 3)

    def test_quorum_waits_for_deadline_and_resets_idle_timer(self):
        b = self.start(4)
        self.send(2, "vote F1 yes")
        self.send(3, "vote F1 yes")
        self.assertEqual(self.close(), {})
        self.assertEqual(b["quorum"], 2)
        self.send(1, "build F1", False)
        self.send(4, "vote F1 no")
        self.assertEqual(self.close(), {})
        self.assertEqual(self.close()["F1"]["state"], "passed")
        self.assertEqual(self.projects["F1"]["last"], 4)
        for _ in range(construction.IDLE_LIMIT - 1):
            self.close()
        self.assertIn("F1", self.projects)
        self.close()
        self.assertNotIn("F1", self.projects)
        self.assertEqual(self.author["coins"], 4)

    def test_no_quorum_even_with_unanimous_support_among_voters(self):
        self.start(3)
        self.send(2, "vote F1 yes")
        self.close()
        self.assertEqual(self.close(), {})
        result = self.close()["F1"]
        self.assertEqual((result["state"], result["yes"], result["quorum"]), ("no_quorum", 1, 2))
        self.assertEqual(result["refund"], 6)
        self.assertNotIn("site-f1", self.s["land"]["buildings"])
        self.assertIn("Нет кворума", city.board(self.s))
        self.close()
        self.assertEqual(self.author["coins"], 10)

    def test_tie_releases_site_and_new_proposal_has_no_old_votes(self):
        self.start(2)
        self.send(2, "vote F1 yes")
        self.send(3, "vote F1 no")
        first = self.close()["F1"]
        self.assertEqual(first["state"], "tie")
        self.assertNotIn("F1", self.projects)
        self.assertEqual(self.author["coins"], 10)
        self.send(1, "propose teacher F1")
        self.close()
        self.assertEqual(self.projects["F1"]["ballot"]["votes"], {})
        self.send(2, "vote F1 no")
        self.send(3, "vote F1 no")
        second = self.close()["F1"]
        self.assertEqual((second["state"], second["no"], second["refund"]), ("rejected", 2, 6))
        self.assertNotEqual(first["opened"], second["opened"])
        self.assertEqual(self.author["coins"], 10)

    def test_departure_loses_deposit_even_if_same_account_returns(self):
        self.start(1)
        self.send(1, "leave")
        self.close()
        self.send(1, "join baker")
        self.send(2, "vote F1 no")
        result = self.close()["F1"]
        self.assertEqual(result["refund"], 0)
        self.assertEqual(self.s["people"]["1"]["coins"], 3)

    def test_one_choice_per_id_across_turns_and_login_changes(self):
        b = self.start(2)
        self.send(2, "vote F1 yes")
        self.send(2, "vote F1 no", False)
        self.send(3, "work")
        self.send(3, "vote F1 yes", False)
        self.close()
        renamed = post(2, "vote F1 no", 3, self.n + 1)
        renamed["user"]["login"] = "NewName"
        city.accept(self.s, [renamed])
        self.assertNotIn("2", self.s["claimed"])
        self.assertEqual(b["votes"], {"2": "yes"})
        self.assertEqual(self.close(), {})
        self.assertEqual(self.close()["F1"]["state"], "passed")

    def test_edited_bot_stale_and_malformed_comments_ignored(self):
        b = self.start(1)
        vote = post(2, "vote F1 yes", 2)
        city.accept(self.s, [dict(vote, updated_at=NOW), post(2, "vote F1 yes", 2, kind="Bot"),
                             post(2, "vote F1 yes", 1), post(2, "vote F1 yes", 3)])
        for cmd in ("vote", "vote F1", "vote F1 yes no", "vote F1 maybe", "vote F1 yes\n/city 2 work",
                    "vote F1 yes F2 no F3 yes F4 yes F5 no F6 yes"):
            self.assertIsNone(city.COMMAND.fullmatch("/city 2 " + cmd))
        self.assertEqual(b["votes"], {})
        self.assertFalse(self.s["claimed"])
        self.send(2, "vote F1 yes")

    def test_multiple_decisions_one_move_all_or_none(self):
        self.add(2)
        self.add(3)
        self.send(1, "propose fisher F1")
        self.send(2, "propose teacher F2")
        self.close()
        for cmd in ("vote F1 yes f1 no", "vote F1 yes F3 no", "vote F1 yes F2 no"):
            self.send(2, cmd, False)
            self.assertFalse(self.projects["F1"]["ballot"]["votes"])
        self.send(3, "vote F1 yes f2 no")
        self.send(1, "vote F2 no")
        self.send(2, "vote F1 yes")
        results = self.close()
        self.assertEqual({k: d["state"] for k, d in results.items()}, {"F1": "passed", "F2": "rejected"})
        self.assertEqual(self.s["people"]["3"]["coins"], 13)

    def test_work_equivalence_for_firm_staff_student_teacher_and_builder(self):
        self.add(2, "baker")
        self.send(2, "open bakery C4")
        self.send(3, "apply bakery")
        self.send(4, "study teacher")
        self.send(5, "join teacher")
        self.send(6, "join builder")
        self.send(1, "propose fisher F1")
        self.close()
        control = deepcopy(self.s)
        for uid in range(2, 7):
            self.send(uid, "vote F1 yes")
            city.accept(control, [post(uid, "work", control["turn"])])
        self.close()
        city.resolve(control, NOW)
        for key in ("people", "firms", "stock", "progress", "limits"):
            if key == "people":
                mastery_fields = ("xp", "mastery_level", "talent_points", "talents", "xp_once", "streak")
                actual = {uid: {k: v for k, v in p.items() if k not in mastery_fields}
                          for uid, p in self.s[key].items()}
                expected = {uid: {k: v for k, v in p.items() if k not in mastery_fields}
                            for uid, p in control[key].items()}
                self.assertEqual(actual, expected, key)
            else:
                self.assertEqual(self.s[key], control[key], key)
        self.assertEqual(self.s["people"]["4"]["level"], 2)
        self.assertEqual(self.s["history"][-1]["production"], control["history"][-1]["production"])

    def test_pre_voting_project_and_accepted_work_survive_migration(self):
        self.add(2)
        self.send(1, "propose fisher F1")
        del self.projects["F1"]["ballot"]
        del self.s["construction"]["voting"]
        self.send(2, "build F1")
        saved = deepcopy(self.s)
        city.migrate(self.s)
        city.migrate(self.s)
        del self.s["construction"]["voting"]
        self.assertEqual(self.s, saved)
        city.migrate(self.s)
        self.assertFalse(self.close())
        self.assertEqual(self.projects["F1"]["progress"], 3)
        self.send(2, "vote F1 no", False)
        self.send(2, "build F1")
