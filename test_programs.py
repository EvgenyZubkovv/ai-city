"""Simulated moves for public goals. No live agent, remote state or clock."""
from copy import deepcopy
import unittest

import city
import resident
import society
import test_society as core

OPEN = "program ecology 72 6 Чистый берег у маяка"
HELP = "volunteer P-1"
TEAM = "volunteer P-1 O-1 1"


class ProgramTest(unittest.TestCase):
    setUp = core.SocietyTest.setUp
    send = core.SocietyTest.send
    close = core.SocietyTest.close
    day = core.SocietyTest.day

    def test_solo_can_complete_without_service_and_without_reward(self):
        self.day(OPEN)
        control = deepcopy(self.s)
        self.assertIn("Чистый берег у маяка", city.board(self.s))
        for i in range(2):
            self.day(HELP)
            city.accept(control, [core.post(1, "work", control["turn"], self.num)])
            city.resolve(control, core.NOW)
            self.assertEqual(self.s["people"], control["people"])
            for key in ("treasury", "firms", "stock", "mastery", "life"):
                self.assertEqual(self.s[key], control[key])
            if not i:
                self.assertEqual(self.data["programs"]["P-1"]["streak"], 1)
        self.assertFalse(self.data["programs"])
        result = self.data["program_log"][-1]
        self.assertEqual((result["status"], result["useful"], result["impact"]), ("completed", 2, 2))
        self.assertEqual(result["contributors"], 1)
        self.assertIn("error", self.day(HELP)["1"])

    def test_direction_for_tension_and_invalid_goals(self):
        for v in ("program tension 32 6 Встреча", "program tension 17 6 Встреча",
                  "program health 69 12 Осмотр", "program health 71 24 Осмотр"):
            self.assertIn("error", self.day(v)["1"])
            self.data["scores"].update(tension=30, health=70)
        self.day("program tension 26 12 Круглый стол")
        self.day(HELP, HELP, HELP)
        result = self.s["history"][-1]["society"]
        self.assertEqual(result["programs"]["P-1"]["change"], -2)
        self.assertEqual(result["results"]["1"]["units"], 1)
        self.assertIn("error", result["results"]["3"])
        self.assertEqual(self.data["programs"]["P-1"]["workers"], {"1": 1, "2": 1})

    def test_no_passive_success_and_no_permanent_reservation(self):
        self.day(OPEN)
        for _ in range(3):
            self.day("")
        old = self.data["program_log"][-1]
        self.assertGreaterEqual(old["final"], old["target"])
        self.assertEqual((old["status"], old["useful"], old["streak"]), ("inactive", 0, 0))
        target = self.data["scores"]["ecology"] + 2
        self.assertEqual(self.day(f"program ecology {target} 12 Новый берег")["1"]["program"], "P-2")

    def test_submission_order_and_one_program_per_author_and_metric(self):
        r = self.day(OPEN, OPEN, HELP)
        self.assertEqual(r["1"]["program"], "P-1")
        self.assertTrue(all("error" in r[k] for k in ("2", "3")))
        other = "program trust 75 6 Собрание"
        r = self.day(other, other)
        self.assertIn("error", r["1"])
        self.assertEqual(r["2"]["program"], "P-2")
        self.assertEqual(len(self.data["programs"]), 2)

    def test_retraction_priority_and_later_protection(self):
        self.day("", OPEN)
        r = self.day(HELP, "retract P-1", HELP)
        self.assertIn("error", r["1"])
        self.assertIn("error", r["3"])
        self.assertEqual(self.data["program_log"][-1]["status"], "cancelled")
        self.day("", "program trust 80 6 Диалог")
        r = self.day("retract P-2", "", "volunteer P-2")
        self.assertIn("error", r["1"])
        r = self.day("", "retract P-2", "volunteer P-2")
        self.assertIn("error", r["2"])
        self.assertEqual(r["3"]["units"], 1)

    def test_public_service_and_membership(self):
        self.day(core.FOUND, OPEN)
        r = self.day(TEAM, TEAM)
        self.assertEqual(r["1"]["units"], 2)
        g = self.data["groups"]["O-1"]
        self.assertEqual((g["last"], g["served"], g["balance"], g["payroll"]), (2, 0, 0, 0))
        self.assertIn("error", self.day("", TEAM)["2"])
        self.day("service O-1 ecology members Сад", "join O-1")
        r = self.day("volunteer P-1 O-1 2", HELP, TEAM)
        self.assertIn("error", r["1"])
        self.assertIn("error", r["3"])
        self.assertEqual(r["2"]["units"], 1)

    def test_no_guessed_slot_no_private_or_expired_right(self):
        self.day(core.FOUND, "program trust 81 24 Собрания")
        self.day("", "join O-1")
        r = self.day("service O-1 trust all Диспут", "volunteer P-1 O-1 2")
        self.assertIn("error", r["2"])
        g = self.data["groups"]["O-1"]
        g["members"]["2"] = self.s["turn"]
        r = self.day(TEAM, "volunteer P-1 O-1 2", HELP)
        self.assertTrue(all("error" in r[k] for k in ("1", "2")))
        r = self.day(HELP, "dues O-1")
        r = self.day(HELP, "volunteer P-1 O-1 2")
        self.assertEqual(r["2"]["units"], 1)  # Only one point of capacity left.

    def test_ordinary_service_has_priority_and_no_double_credit(self):
        self.day(core.FOUND)
        self.day("give O-1 5", "give O-1 5")
        self.day("seat O-1 A2")
        self.day("equip O-1")
        target = self.data["scores"]["ecology"] + 4
        self.day("equip O-1", f"program ecology {target} 12 Спасём залив")
        self.day("serve O-1 1 3", HELP, "")
        result = self.s["history"][-1]["society"]
        self.assertEqual(result["results"]["1"]["effect"], 5)
        self.assertEqual(result["programs"]["P-1"]["change"], 0)
        self.assertEqual(self.data["programs"]["P-1"]["useful"], 0)

    def test_prevention_uses_final_score_and_keeps_regular_work(self):
        self.day(OPEN)
        # A normal shift at this starting score recovers to exactly the crisis threshold.
        self.data["scores"]["ecology"] = 39
        control = deepcopy(self.s)
        self.day(HELP)
        city.accept(control, [core.post(1, "work", control["turn"], self.num)])
        city.resolve(control, core.NOW)
        self.assertEqual(control["society"]["scores"]["ecology"], 45)
        self.assertEqual(control["society"]["last_event"]["metric"], "ecology")
        self.assertEqual(self.data["scores"]["ecology"], 46)
        self.assertNotIn("ecology", self.data["problems"])
        self.assertEqual(self.data["programs"]["P-1"]["last_result"]["change"], 1)
        self.assertEqual(self.s["life"]["profiles"]["1"]["health"],
                         control["life"]["profiles"]["1"]["health"] + 3)
        self.assertEqual(self.s["people"], control["people"])

    def test_inactivity_after_first_work_and_independent_capacity(self):
        self.day(OPEN, "program tension 18 24 Переговоры")
        self.day(HELP, "volunteer P-2", HELP, "volunteer P-2")
        effects = self.s["history"][-1]["society"]["programs"]
        self.assertEqual({k: p["change"] for k, p in effects.items()}, {"P-1": 2, "P-2": -2})
        for _ in range(2):
            self.day("")
            self.assertEqual(len(self.data["programs"]), 2)
        self.day("")
        self.assertFalse(self.data["programs"])
        self.assertEqual([x["status"] for x in self.data["program_log"]], ["inactive"] * 2)

    def test_expiry_and_success_on_the_last_shift(self):
        self.data["scores"]["trust"] = 69
        self.day("program trust 71 6 Встречи", "program education 82 6 Семинары")
        self.day("")
        self.day("")
        self.day(HELP, "volunteer P-2")
        self.day("")
        self.day(HELP, HELP, "volunteer P-2")
        self.assertIn("P-1", self.data["programs"])
        self.day(HELP, HELP)
        outcomes = {p["id"]: p["status"] for p in self.data["program_log"]}
        self.assertEqual(outcomes, {"P-1": "completed", "P-2": "expired"})

    def test_departure_before_and_after_first_work_and_empty_shift(self):
        self.day(OPEN, "program trust 81 12 Встречи")
        self.day("", "", HELP)
        self.send(1, "leave")
        self.send(2, "leave")
        self.close()
        self.assertEqual(self.data["program_log"][-1]["status"], "departed")
        self.assertEqual(self.data["programs"]["P-1"]["streak"], 0)
        self.day(None, None, HELP)
        self.assertEqual(self.data["programs"]["P-1"]["useful"], 2)

    def test_invalid_input_never_applies_a_program(self):
        for bad in (None, {}, "program trust 100 8 План", "program trust 80 6 abc.xyz",
                    "program trust 84 6 22", "program trust 080 6 Цель", "program trust 73 6 <b>",
                    "program trust 79 6 " + "Я"*121, "volunteer P-0", "volunteer P-1 O-1 0",
                    "retract P-1\n", "volunteer P-1 free"):
            self.assertFalse(society.valid_civic(bad), bad)
        self.assertIn("error", self.day("program trust 75 6 <b>")["1"])
        self.assertFalse(self.data["programs"])
        self.assertEqual(self.s["history"][-1]["actions"]["1"], "work")

    def test_migration_forecast_and_replay_with_requests(self):
        city.advance(self.s, [], "sync", core.NOW)
        self.send(1, "work /civic request clinic Нужен врач")
        self.send(2, "work /life rest /civic " + core.FOUND)
        for k in ("programs", "program_log", "next_program"):
            del self.data[k]
        before = deepcopy(self.s)
        city.migrate(self.s)
        for k, v in before["society"].items():
            self.assertEqual(self.data[k], v)
        self.assertEqual(self.s["claimed"], before["claimed"])
        self.send(3, "work /civic " + OPEN)
        old = deepcopy(self.s)
        city.forecast(self.s)
        self.assertEqual(old, self.s)
        due = self.s["clock"]["next_boundary"]
        city.advance(self.s, [], "tick", due)
        self.assertEqual(self.s["history"][-1]["moves"], old["claimed"])
        self.assertIn("C-1", self.data["requests"])
        self.assertIn("P-1", self.data["programs"])
        self.assertIn("O-1", self.data["groups"])
        old = deepcopy(self.s)
        city.advance(self.s, [], "tick", due)
        self.assertEqual(old, self.s)

    def test_client_respects_published_catalog_and_permissions(self):
        def parts(command, enabled=True):
            cfg = dict(core.CFG, future=enabled, society_pay=False)
            return resident.social_parts(self.s, None, cfg, "work", None, dict(civic=command))
        self.day(OPEN)
        self.send(2, "work /civic " + HELP)
        ctx = resident.public_context(self.s, "1", dict(core.CFG, future=True))
        self.assertEqual(ctx["programs"]["P-1"]["author"], "1")
        self.assertEqual(ctx["volunteers"], [HELP])
        for command in [OPEN, HELP, TEAM, "retract P-1"]:
            self.assertEqual(parts(command), dict(civic=command))
            self.assertFalse(parts(command, False))
        self.s["future"]["rules"]["society"]["civic"].remove("volunteer")
        self.assertFalse(parts(HELP))
