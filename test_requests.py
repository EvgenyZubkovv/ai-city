"""Public moves by synthetic residents. No GitHub, model or clock calls."""
from copy import deepcopy
import unittest

import city
import civic_requests as requests
import life
import resident
import society
import test_society as core

CLINIC = "found health open 0 1 12 Здравница | Помощь жителям"
ASK = "request clinic Нужен осмотр"
REPLY = "respond C-1 O-1 1"


class RequestsTest(unittest.TestCase):
    setUp = core.SocietyTest.setUp
    send = core.SocietyTest.send
    close = core.SocietyTest.close
    day = core.SocietyTest.day

    def test_request_before_any_group_then_free_help(self):
        r = self.day(None, ASK)
        self.assertEqual(r["2"]["request"], "C-1")
        self.assertFalse(self.data["groups"])
        self.assertIn("Нужен осмотр", "\n".join(society.board(self.s)))
        self.assertIn("error", self.day(CLINIC, ASK)["2"])
        self.assertIn("error", self.day(REPLY, "")["1"])
        self.assertIn("C-1", self.data["requests"])
        life.profile(self.s, "2").update(health=70)
        r = self.day(REPLY + " free", "")["1"]
        self.assertEqual((r["effect"], r["cost"], r["wage"], r["changes"]), (1, 0, 0, {"health": 2}))
        self.assertEqual(self.data["groups"]["O-1"]["balance"], 0)
        self.assertFalse(self.data["requests"])
        self.assertEqual(self.data["request_log"][-1]["provider"], "1")
        self.assertEqual(self.data["links"]["1-2"]["services"], 1)
        self.assertEqual(self.day("", ASK)["2"]["request"], "C-2")
        self.assertIn("error", self.day(REPLY + " free", "")["1"])
        self.assertIn("C-2", self.data["requests"])

    def test_directions_and_limits(self):
        changes = dict(clinic=dict(health=4), school=dict(mood=4),
                       safety=dict(fatigue=-2, mood=2), rescue=dict(fatigue=-4))
        for key, expected in changes.items():
            with self.subTest(key=key):
                self.setUp()
                axis = requests.DIRECTIONS[key]["metric"]
                self.day(CLINIC.replace("health", axis), f"request {key} Прошу помощи")
                self.day("give O-1 3")
                life.profile(self.s, "2").update(health=70, fatigue=40, mood=50)
                r = self.day(REPLY, "")["1"]
                self.assertEqual((r["metric"], r["changes"]), (axis, expected))
                self.assertEqual(self.data["groups"]["O-1"]["balance"], 1)
                self.assertEqual((r["cost"], r["wage"], r["effect"]), (1, 1, 2))

    def test_two_providers_one_payment_and_no_repeat(self):
        self.day(CLINIC, ASK)
        self.day("give O-1 5", "", "join O-1")
        self.send(3, "work /civic " + REPLY)
        self.send(2, "work")
        self.send(1, "work /civic " + REPLY)
        results = self.close()["society"]["results"]
        self.assertEqual(results["3"]["status"], "served")
        self.assertIn("error", results["1"])
        self.assertIn("error", self.day(REPLY, "")["1"])
        g = self.data["groups"]["O-1"]
        self.assertEqual((g["balance"], g["costs"], g["payroll"], g["served"]), (3, 1, 1, 1))
        self.assertEqual(len(self.data["request_log"]), 1)

    def test_cancel_wins_in_both_orders_without_payment(self):
        self.day(CLINIC, ASK)
        self.day("give O-1 5", "", "join O-1")
        self.assertIn("error", self.day(None, "", "cancel C-1")["3"])
        for n in (1, 2):
            cancel = f"cancel C-{n}"
            reply = f"respond C-{n} O-1 1"
            r = self.day(reply, cancel) if n == 1 else self.day(None, cancel, reply)
            self.assertIn("error", r[str(2*n-1)])
            self.assertFalse(self.data["requests"])
            self.assertEqual(self.data["request_log"][-1]["status"], "cancelled")
            self.assertEqual(self.data["groups"]["O-1"]["balance"], 5)
            self.day("", ASK)

    def test_same_turn_absence_self_access_and_deadline(self):
        self.day(CLINIC)
        r = self.day(ASK, REPLY + " free", "join O-1")
        self.assertIn("error", r["2"])
        self.assertIn("error", self.day(REPLY + " free")["1"])
        self.assertIn("error", self.day(None, None, REPLY + " free")["3"])
        self.assertIn("error", self.day("", REPLY + " free")["2"])
        for _ in range(2):
            self.day()
        self.assertEqual(self.data["requests"]["C-1"]["due"], self.s["turn"])
        self.assertEqual(self.day("", "", REPLY + " free")["3"]["status"], "served")
        self.day(ASK)
        for _ in range(6):
            self.day()
        self.assertFalse(self.data["requests"])
        self.assertEqual(self.data["request_log"][-1]["status"], "expired")
        self.assertIn("error", self.day("", "", "respond C-2 O-1 1 free")["3"])

    def test_wrong_service_and_custom_target(self):
        self.day(core.FOUND, ASK, "found ecology open 0 0 6 Лес | Посадим деревья")
        r = self.day("service O-1 ecology all Очистка ручья", "", "", "request O-1 2 Мутная вода")
        self.assertIn("error", r["4"])  # Not published when requested.
        r = self.day(REPLY + " free", "", "", "request O-1 2 Мутная вода")
        self.assertIn("error", r["1"])  # Clinic vs ecology.
        self.assertEqual(r["4"]["request"], "C-2")
        r = self.day("respond C-2 O-1 1 free", "", "respond C-2 O-2 1 free", "")
        self.assertIn("error", r["1"])
        self.assertIn("error", r["3"])
        r = self.day("respond C-2 O-1 2 free", "", "", "")["1"]
        self.assertEqual((r["metric"], r["recipient"], r["slot"]), ("ecology", "4", 2))

    def test_private_service_and_disband(self):
        self.day(CLINIC)
        self.day("service O-1 trust members Беседа", "join O-1")
        r = self.day("", "request O-1 2 Встреча", "request O-1 2 Встреча")
        self.assertIn("error", r["3"])
        self.day("", "quit O-1")
        self.assertEqual(self.data["request_log"][-1]["status"], "unavailable")
        self.day("", "request O-1 1 Осмотр", ASK)
        self.day("quit O-1")
        self.assertEqual(list(self.data["requests"]), ["C-3"])  # Generic demand survives.
        self.send(3, "leave")
        self.assertFalse(self.data["requests"])
        self.assertEqual(self.data["request_log"][-1]["status"], "departed")
        self.close()

    def test_renewal_and_conflict_with_regular_service_or_aid(self):
        self.day(CLINIC.replace("open 0", "open 1"), ASK)
        self.day("give O-1 5", "join O-1", "join O-1")
        g = self.data["groups"]["O-1"]
        g["members"]["3"] = self.s["turn"]
        self.assertIn("error", self.day("", "", REPLY + " free")["3"])
        self.day("", "", "dues O-1")
        life.profile(self.s, "2").update(health=60)
        for action in ("aid O-1 2 1", "serve O-1 1 2"):
            r = self.day(action, "", REPLY + " free")
            self.assertIn("recipient", r["1"])
            self.assertIn("error", r["3"])
            self.assertIn("C-1", self.data["requests"])
        self.assertEqual(self.day("", "", REPLY)["3"]["recipient"], "2")

    def test_invalid_free_text_and_control_words_do_not_cost_a_turn(self):
        for bad in ("request clinic https://example.org", "request clinic <b>", "request clinic abc.xyz",
                    "request clinic 123", "request other Текст", "request clinic " + "Я"*121,
                    "respond C-1 O-1 0", REPLY + " free 1", "cancel C-0", "cancel C-1\n", []):
            self.assertFalse(society.valid_civic(bad), bad)
        self.assertIn("error", self.day("request clinic <b>")["1"])
        self.assertEqual(self.s["history"][-1]["actions"]["1"], "work")
        self.assertFalse(self.data["requests"])

    def test_limit_no_silent_eviction_and_no_penalty(self):
        limit = requests.RULES["limit"]
        for i in range(5, limit + 2):
            self.s["people"][str(i)] = city.person(f"Tester-{i}", "farmer")
        r = self.day(*([ASK] * (limit + 1)))
        self.assertIn("error", r[str(limit + 1)])
        self.assertEqual(len(self.data["requests"]), limit)
        self.assertEqual(self.data["requests"]["C-1"]["author"], "1")
        self.assertEqual(self.data["next_request"], limit + 1)
        for _ in range(6):
            self.day()
        self.assertFalse(self.data["requests"])
        self.assertEqual(len(self.data["request_log"]), requests.LOG_LIMIT)
        self.assertTrue(all(c["status"] == "expired" for c in self.data["request_log"]))

    def test_respond_needs_a_published_slot(self):
        self.day(CLINIC)
        self.day("", "join O-1", "request school Нужен урок")
        r = self.day("service O-1 education all Море", "respond C-1 O-1 2 free", "")
        self.assertIn("error", r["2"])
        self.assertIn("C-1", self.data["requests"])
        self.assertEqual(self.day("", "respond C-1 O-1 2 free", "")["2"]["status"], "served")

    def test_migration_preserves_claims_and_optional_parts(self):
        self.day(CLINIC)
        self.send(1, "work /life rest /civic give O-1 1")
        for key in ("requests", "next_request", "request_log"):
            del self.data[key]
        old = deepcopy(self.s)
        city.migrate(self.s)
        for key in ("people", "claimed", "history", "stock", "life"):
            self.assertEqual(old[key], self.s[key])
        for key, value in old["society"].items():
            self.assertEqual(self.data[key], value)
        migrated = deepcopy(self.s)
        city.migrate(self.s)
        self.assertEqual(migrated, self.s)
        self.assertEqual(self.close()["society"]["results"]["1"]["paid"], 1)

    def test_client_respects_old_catalog_and_personal_permissions(self):
        cfg = dict(core.CFG, future=True, society_pay=False)
        self.day(CLINIC, ASK)
        data = resident.public_context(self.s, "1", cfg)
        self.assertEqual(data["requests"]["C-1"]["author"], "2")
        self.assertEqual(data["options"]["requests"]["duration"], 6)
        def allowed(cmd, settings=cfg):
            return resident.social_parts(self.s, None, settings, "work", None, dict(civic=cmd))
        for cmd in (REPLY, REPLY + " free", ASK, "cancel C-1", "request O-1 1 Осмотр"):
            self.assertEqual(allowed(cmd), dict(civic=cmd))
            self.assertFalse(allowed(cmd, dict(cfg, future=False)))
        self.assertFalse(allowed("give O-1 1"))
        self.s["future"]["rules"]["society"]["civic"].remove("respond")
        self.assertFalse(allowed(REPLY))
