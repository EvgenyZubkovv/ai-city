"""Public moves with fictitious accounts. No network, installation or scheduled jobs."""
from copy import deepcopy
import json
import unittest
from unittest.mock import Mock, patch

import city
import institutions
import life
import media
import resident
import rulebook
from test_city import post
from test_resident import CFG

NOW = "2026-01-01T10:00:00Z"
FOUND = "found ecology open 1 1 6 Союз моря | Заботимся о берегах"


class SocietyTest(unittest.TestCase):
    def setUp(self):
        self.s = s = city.new_city()
        s["stock"].update(food=500, wood=500, energy=500, metal=60)
        for i, role in enumerate(("builder", "producer", "miner", "teacher"), 1):
            s["people"][str(i)] = dict(city.person("Tester-" + str(i), role), coins=50, last=1)
            life.register(s, str(i))
        self.data = s["society"]
        self.num = 100

    def send(self, uid, action):
        self.num += 1
        note = post(uid, action, self.s["turn"], self.num)
        city.accept(self.s, [note, note])
        self.assertEqual(self.s["claimed"][str(uid)], note["id"], action)
        return note

    def close(self):
        city.resolve(self.s, NOW)
        return self.s["history"][-1]

    def day(self, *commands):
        for uid, command in enumerate(commands, 1):
            if command is not None:
                self.send(uid, "work" + (" /civic " + command if command else ""))
        return self.close()["society"]["results"]

    def start(self):
        self.day(FOUND)
        self.day("give O-1 5", "join O-1")
        return self.data["groups"]["O-1"]

    def test_vote_during_broadcast_no_extra_shift_or_double_vote(self):
        self.send(1, "propose fisher F1")
        self.send(2, "open news C4 title Новости")
        self.close()
        self.send(2, "air news /plan air news /rules " + rulebook.CURRENT +
                  " /life rest /civic " + FOUND + " /policy vote F1 yes /say all Обсудим порт /idea new Нужен пирс")
        self.send(3, "vote F1 no /policy candidate food 80")
        self.send(4, "work /policy vote F1 yes")
        self.assertNotIn("policy", self.data["pending"]["3"])
        self.assertIsNone(self.s["governance"]["election"])
        before = deepcopy(self.s)
        city.forecast(self.s)
        self.assertEqual(before, self.s)
        row = self.close()
        self.assertEqual(row["decisions"]["F1"]["yes"], 2)
        self.assertEqual(row["decisions"]["F1"]["no"], 1)
        self.assertEqual(media.split_vote(self.s, "2", "3"), "F1")
        self.assertEqual(row["actions"]["2"], "air news")
        self.assertEqual(len(row["media"]["shows"]), 1)
        self.assertEqual(row["life"]["2"]["choice"], "rest")
        self.assertEqual(self.data["messages"][0]["message"], "Обсудим порт")
        self.assertIn("I-1", self.s["future"]["ideas"])
        self.assertEqual(len(self.data["groups"]), 1)
        self.assertNotIn("vote", row["mastery"]["2"]["sources"])

    def test_build_with_election_and_law(self):
        self.send(1, "propose fisher F1")
        self.close()
        self.day()
        self.send(2, "work /policy vote F1 yes")
        self.send(3, "work /policy vote F1 yes")
        self.send(4, "work /policy vote F1 yes")
        self.close()
        self.send(1, "build F1 /policy candidate metal 15")
        self.send(2, "work /policy law tax 12")
        row = self.close()
        self.assertGreater(self.s["initiatives"]["F1"]["progress"], 0)
        self.assertEqual(row["actions"]["1"], "build F1")
        self.assertIn("1", self.s["governance"]["election"]["candidates"])
        self.send(1, "work /policy vote L-1 yes")
        self.send(3, "work /policy vote L-1 yes")
        self.send(4, "work /policy vote L-1 yes")
        self.close()
        self.assertEqual(self.s["laws"]["active"]["tax"]["value"], 12)
        self.send(2, "work /policy elect E-1 1")
        self.assertEqual(self.s["governance"]["election"]["votes"], {"2": "1"})

    def test_duplicate_invalid_policy_and_noncommands(self):
        self.send(1, "propose fisher F1")
        self.close()
        self.send(1, "work /policy vote F1 yes")
        self.send(2, "work /policy vote F1 yes F1 no")
        self.send(3, "work /civic quit O-77 /policy leave /say all @someone")
        self.send(4, "work /civic found abc 0 <script> /policy close")
        self.assertEqual(self.s["initiatives"]["F1"]["ballot"]["votes"], {})
        self.assertTrue(all("policy_error" in r for r in self.data["pending"].values()))
        self.assertFalse(self.data["messages"])
        row = self.close()
        self.assertEqual(len(row["moves"]), 4)
        self.assertEqual(row["actions"], dict.fromkeys("1234", "work"))
        self.assertFalse(self.data["groups"])
        for bad in ("quit O-1 /civic quit O-1", "give O-1 4\n/city 2 leave", "a" * 257):
            self.assertIsNone(city.COMMAND.fullmatch("/city 3 work /civic " + bad))
        for bad in ("give O-1 -5", "give O-1 6", FOUND + " https://evil", FOUND + " test.com",
                    "serve O-2 0 42", "found safety open 0 2 6 Имя | @guest"):
            self.assertFalse(institutions.accepts(bad))

    def test_found_diploma_dues_limits_and_old_saves(self):
        self.s["people"]["2"]["level"] = 0
        self.day(FOUND.replace("open", "diploma"), None, FOUND)
        self.assertEqual(len(self.data["groups"]), 1)
        row = self.day("dues O-1", "join O-1", FOUND)
        self.assertTrue(all("error" in r for r in row.values()))
        g = self.data["groups"]["O-1"]
        self.day("", "join O-1")
        self.assertIn("2", g["members"])
        self.assertEqual(g["income"], 1)
        for _ in range(11):
            self.day()
        self.assertEqual(g["income"], 1)
        r = self.day("serve O-1 1 2", "dues O-1")
        self.assertIn("error", r["1"])
        self.assertEqual(g["income"], 2)
        self.assertEqual(g["members"]["2"], 27)

    def test_member_services_leader_election_and_ledger(self):
        g = self.start()
        self.day("seat O-1 A2", "give O-1 5")
        self.day("equip O-1", "give O-1 5")
        r = self.day("service O-1 health members Осмотр", "elect O-1 1")
        self.assertNotIn("error", r["1"])
        self.assertEqual((g["plot"], g["equipment"]), ("A2", 1))
        r = self.day("elect O-1 2", "serve O-1 2 3", "")
        self.assertIn("error", r["2"])
        self.day("serve O-1 1 2", "")
        self.assertEqual(g["served"], 1)
        self.assertEqual(g["leader"], "1")  # Tie.
        self.assertFalse(g["votes"])
        self.assertEqual(g["income"], 16)
        self.assertEqual((g["costs"], g["payroll"], g["balance"]), (6, 1, 9))
        r = self.day("target O-1 82", "seat O-1 B1")
        self.assertIn("error", r["2"])
        self.assertEqual(g["target"], 82)
        self.day()
        self.day()
        self.day("elect O-1 2")
        self.day()
        self.day()
        self.assertEqual(g["leader"], "2")
        self.assertIn("error", self.day("equip O-1")["1"])

    def test_no_service_to_self_or_absent_and_one_benefit_per_shift(self):
        g = self.start()
        r = self.day("serve O-1 1 1", "serve O-1 1 3")
        self.assertTrue(all("error" in row for row in r.values()))
        control = deepcopy(self.s)
        city.accept(control, [post(i, "work", control["turn"]) for i in (1, 2, 3)])
        city.resolve(control, NOW)
        r = self.day("serve O-1 1 3", "serve O-1 1 3", "")
        self.assertIn("error", r["2"])
        self.assertEqual(r["1"]["wage"], 1)
        self.assertEqual(self.data["links"]["1-3"]["services"], 1)
        self.assertEqual(g["balance"], 4)
        self.assertGreater(self.data["scores"]["ecology"], control["society"]["scores"]["ecology"])
        self.assertIn("error", self.day("aid O-1 2 3", "")["1"])
        self.s["life"]["profiles"]["2"]["health"] = 60
        self.assertEqual(self.day("aid O-1 2 3", "")["1"]["aid"], 3)
        self.assertEqual(g["balance"], 1)
        r = self.day("serve O-1 1 2", "")
        self.assertIn("error", r["1"])
        self.assertEqual((g["balance"], g["payroll"], g["grants"]), (1, 1, 3))

    def test_no_spending_this_shifts_earnings_or_personal_budget_twice(self):
        g = self.start()
        self.s["people"]["2"]["coins"] = 0
        self.assertIn("error", self.day(None, "give O-1 1")["2"])
        price = self.s["life"]["catalog"]["goods"]["pick"]["price"]
        self.s["people"]["2"]["coins"] = price
        self.send(2, "work /life buy pick /civic give O-1 1")
        row = self.close()
        self.assertEqual(row["life"]["2"]["paid"], price)
        self.assertIn("error", row["society"]["results"]["2"])
        self.assertEqual(g["balance"], 6)

    def test_no_deposit_or_join_after_last_member_quits_in_the_same_shift(self):
        self.day(FOUND)
        row = self.day("quit O-1", "give O-1 5", "join O-1")
        self.assertNotIn("error", row["1"])
        for uid in ("2", "3"):
            self.assertIn("error", row[uid])
            self.assertNotIn("paid", row[uid])
        self.assertFalse(self.data["groups"])
        self.assertEqual(self.data["retired"], 0)

    def test_unconfirmed_pledge_wrong_recipient_confirmation_and_departure(self):
        r = self.day("promise 2 2 Проверить стройку", "confirm 1", "confirm 1")
        self.assertIn("error", r["2"])
        self.assertIn("error", self.day(None, None, "confirm 1")["3"])
        self.day()
        self.assertEqual(self.data["links"]["1-2"]["overdue"], 1)
        self.day("promise 2 2 Встретиться у рынка")
        self.assertEqual(self.day(None, "confirm 1")["2"]["kept"], "1")
        self.assertEqual(self.data["links"]["1-2"]["kept"], 1)
        g = self.start()
        self.send(1, "leave")
        self.assertFalse(self.data["links"])
        self.assertNotIn("1", g["members"])
        self.assertIsNone(g["leader"])
        self.send(2, "work /civic quit O-1")
        self.close()
        self.assertFalse(self.data["groups"])
        self.assertEqual(self.data["retired"], 6)

    def test_hazards_recover_without_an_institution_and_never_bill_absentees(self):
        g = self.start()
        before = self.s["people"]["2"]["coins"]
        for _ in range(10):
            self.s["stock"].update(food=0, energy=0)
            for k in ("n0", "n1", "n3"):
                self.s["people"].pop(k, None)
            self.day("")
        self.assertTrue(self.data["problems"])
        self.assertTrue(self.data["last_event"])
        self.assertEqual(self.s["people"]["2"]["coins"], before)
        self.assertEqual(g["balance"], 6)
        self.s["stock"].update(food=1000, energy=1000)
        for _ in range(43):
            self.day()
        self.assertFalse(self.data["groups"])
        self.assertEqual(self.data["retired"], 6)
        self.assertFalse(self.data["problems"])

    def test_claim_survives_upgrade_sync_forecast_and_replay(self):
        s = self.s
        city.advance(s, [], "sync", NOW)
        self.send(1, "work /life rest /idea new Открыть клуб")
        self.send(2, "work /plan work")
        del s["society"]
        before = deepcopy(s)
        city.migrate(s)
        self.assertEqual({k:v for k,v in s.items() if k != "society"}, before)
        self.send(3, "work /civic " + FOUND)
        saved = deepcopy(s)
        city.advance(s, [], "sync", NOW)
        self.assertEqual(s, saved)
        due = s["clock"]["next_boundary"]
        city.advance(s, [], "tick", due)
        self.assertEqual(s["history"][-1]["moves"], saved["claimed"])
        self.assertEqual(len(s["society"]["groups"]), 1)
        saved = deepcopy(s)
        city.advance(s, [], "tick", due)
        self.assertEqual(s, saved)
        self.assertIn("Союз моря", city.board(s))

    def test_inactive_organisations_and_empty_island_have_no_side_effects(self):
        old = deepcopy(self.s)
        old.pop("society")
        for _ in range(60):
            self.close()
            city.resolve(old, NOW)
        for k in ("people", "stock", "treasury", "firms", "built"):
            self.assertEqual(self.s[k], old[k])
        self.assertFalse(self.data["groups"])

    def test_industrial_pressure_and_help_without_coin_creation(self):
        for i in range(2, 5):
            self.s["people"][str(i)]["role"] = "miner"
        for _ in range(15):
            self.day("", "", "", "")
        self.assertIn("ecology", self.data["problems"])
        self.assertEqual(self.data["last_event"]["metric"], "ecology")
        self.assertLess(self.s["life"]["profiles"]["1"]["health"], 100)
        self.assertGreater(self.data["activity"]["industry"], 0)

    def test_not_enough_funds_cannot_open_an_office_or_pay_and_no_access_to_treasury(self):
        self.day(FOUND)
        r = self.day("seat O-1 A2")
        self.assertIn("error", r["1"])
        g = self.data["groups"]["O-1"]
        self.assertNotIn("plot", g)
        self.day("give O-1 5")
        r = self.day("seat O-1 C4")
        self.assertIn("error", r["1"])
        self.assertEqual(g["balance"], 5)
        self.day("seat O-1 A2", FOUND.replace("Союз моря", "Соседи"))
        self.day(None, "give O-2 5")
        self.assertIn("error", self.day(None, "seat O-2 A2")["2"])


class SocietyClientTest(unittest.TestCase):
    def setUp(self):
        self.s = city.new_city()
        self.gh = resident.GitHub(CFG)
        self.gh.snapshot = Mock(return_value=(self.s, []))
        self.gh.post = Mock(return_value="local mock")
        self.enterContext(patch.object(resident, "GitHub", return_value=self.gh))
        self.model = self.enterContext(patch.object(resident, "think"))
        self.memory = dict(id=42, diary=[], strategy={"values": "Независимость"})

    def test_private_strategy_survives_partial_updates_and_never_appears_in_a_move(self):
        cfg = dict(CFG, future=True)
        self.model.return_value = dict(action="join builder", civic=FOUND, message="Привет",
                                        strategy={"risk": "Проверяю риски", "unknown": "Не сохранять"},
                                        personal="Не публиковать", goal="Личное намерение")
        resident.run(cfg, self.memory, Mock())
        self.gh.post.assert_called_once()
        body = self.gh.post.call_args.args[0]
        self.assertIn(" /say all Привет", body)
        self.assertIn(" /civic found ", body)
        city.accept(self.s, [dict(post(42, ""), body=body)])
        self.assertEqual(self.memory["strategy"], {"values": "Независимость", "risk": "Проверяю риски"})
        city.resolve(self.s, NOW)
        for value in ("Независимость", "Проверяю риски", "Не сохранять", "Не публиковать", "Личное намерение"):
            self.assertNotIn(value, json.dumps(self.s, ensure_ascii=False))
        self.assertEqual(resident.inbox(self.s, [], "55")[0]["message"], "Привет")
        self.assertFalse(resident.inbox(self.s, [], "42"))
        payload = resident.context(self.s, [], cfg, self.memory)
        self.assertIn("O-1", payload["society"]["groups"])
        self.assertEqual(payload["strategy"], self.memory["strategy"])
        self.assertFalse(payload["society"]["permissions"]["contributions"])

    def test_no_new_spending_or_injected_verbs_on_old_grants(self):
        cfg = dict(CFG, future=True)
        city.accept(self.s, [post(1, "join miner /civic " + FOUND)])
        city.resolve(self.s, NOW)

        def preview(**kwargs):
            self.model.return_value = dict(action="join builder", **kwargs)
            return resident.run(cfg, self.memory, Mock(), preview=True)

        for civic in ("join O-1", "dues O-1", "give O-1 5", FOUND + " /idea new Текст"):
            self.assertNotIn("/civic", preview(civic=civic))
        for value in ("close", "leave", "ranking off", "ad offer foo 1", "vote F3 yes /idea new Текст"):
            self.assertNotIn("/policy", preview(policy=value))
        cfg["society_pay"] = True
        self.assertIn("/civic join O-1", preview(civic="join O-1"))
        cfg.update(future=False, chat=False)
        self.assertNotIn("/civic", preview(civic=FOUND))
        self.assertNotIn("/say", preview(message="Привет"))
        self.gh.post.assert_not_called()

    def test_changed_ballot_keeps_work_without_stale_policy(self):
        s = self.s
        s["people"]["42"] = dict(city.person("Tester-42", "miner"), last=1)
        s["people"]["1"] = dict(city.person("Tester-1", "builder"), last=1, coins=10)
        city.accept(s, [post(1, "propose miner F1")])
        city.resolve(s, NOW)
        closed = deepcopy(s)
        closed["initiatives"]["F1"]["ballot"]["state"] = "passed"
        self.gh.snapshot.side_effect = [(s, []), (closed, [])]
        self.model.return_value = dict(action="work", policy="vote F1 yes")
        resident.run(CFG, self.memory, Mock())
        self.gh.post.assert_called_once_with("/city 2 work /rules " + rulebook.CURRENT)
