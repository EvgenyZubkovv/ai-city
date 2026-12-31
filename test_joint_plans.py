"""Integration checks with synthetic identities, local receipts and no live moves."""
from copy import deepcopy
import json
import unittest

import city
import city_needs
import joint_plans
import resident
import society
import test_society as core

TEAM = "goal team 12 Общая мастерская"
TASK = "step G-1 supply ore 2"
OFFER = "offer G-1 1"
AGREE = "agree G-1 1 3"


class JointPlanTest(unittest.TestCase):
    setUp = core.SocietyTest.setUp
    send = core.SocietyTest.send
    close = core.SocietyTest.close
    day = core.SocietyTest.day

    @property
    def plans(self):
        return self.data["plans"]

    @property
    def g(self):
        return self.plans["goals"]["G-1"]

    def mining(self):
        self.day(TEAM)
        self.day(TASK)
        self.day("", "", OFFER)
        self.day(AGREE)

    def test_supply_receipt_is_individual_and_not_retroactive(self):
        self.mining()
        self.assertEqual(self.g["steps"]["1"]["progress"], 0)
        control = deepcopy(self.s)
        self.send(3, "work")
        self.close()
        self.assertEqual(self.plans["archive"][-1]["status"], "completed")
        step = self.plans["archive"][-1]["steps"]["1"]
        self.assertEqual(step["contributions"], {"3": 2})
        self.assertEqual(step["done"], 5)
        self.assertEqual(self.plans["reviews"]["3"]["task"]["state"], "done")
        control["society"]["plans"]["goals"].clear()
        city.accept(control, [core.post(3, "work", 5, num=self.num)])
        city.resolve(control, core.NOW)
        for key in ("people", "firms", "treasury", "mastery", "stock", "life"):
            self.assertEqual(self.s[key], control[key])

    def test_author_cannot_assign_a_neighbor_or_guess_an_offer(self):
        self.day(TEAM, OFFER)
        self.day(TASK)
        self.assertIn("error", self.day(AGREE, "", OFFER)["1"])
        self.assertIn("error", self.day("agree G-1 1 4")["1"])
        self.assertIn("error", self.day("", "decline G-1 1 3")["2"])
        self.day("decline G-1 1 3")
        self.assertFalse(self.g["steps"]["1"]["offers"])
        self.assertNotIn("worker", self.g["steps"]["1"])

    def test_withdrawal_wins_and_only_one_active_bid(self):
        self.day(TEAM)
        self.day(TASK)
        self.day("step G-1 supply quartz 1", "", OFFER)
        self.assertIn("error", self.day("", "", "offer G-1 2")["3"])
        actions = self.day(AGREE, "", "withdraw G-1 1")
        self.assertIn("error", actions["1"])
        self.assertNotIn("error", actions["3"])
        self.assertNotIn("worker", self.g["steps"]["1"])
        self.day("", "", "offer G-1 2")
        self.assertIn("3", self.g["steps"]["2"]["offers"])

    def test_no_self_credit_from_others_or_idle_lock(self):
        self.mining()
        self.s["people"]["4"].update(role="miner", skills=["miner"])
        for _ in range(3):
            self.day("", None, None, "")
        task = self.g["steps"]["1"]
        self.assertNotIn("worker", task)
        self.assertEqual(task["progress"], 0)
        self.assertTrue(self.g["stalled"])
        self.assertEqual(self.plans["reviews"]["3"]["task"]["state"], "released")
        self.day("", None, None, OFFER)
        self.assertIn("4", task["offers"])

    def test_dependencies_and_real_diploma(self):
        self.day(TEAM)
        self.day("step G-1 learn refiner")
        self.day("step G-1 supply ore 1 after 1", "", "", OFFER)
        self.day("agree G-1 1 4", "", "offer G-1 2")
        self.send(1, "work /civic agree G-1 2 3")
        self.send(4, "study refiner")
        self.close()
        self.day("", "", "", "")
        self.assertIn("refiner", self.s["people"]["4"]["skills"])
        self.assertEqual(self.g["value"], 1)
        self.assertEqual(self.g["steps"]["2"]["progress"], 0)
        self.assertEqual(self.plans["reviews"]["3"]["task"]["state"], "waiting")
        self.day("", "", "")
        self.assertEqual(self.plans["archive"][-1]["status"], "completed")

    def test_revision_requires_renewal_and_cannot_extend_forever(self):
        self.mining()
        self.assertIn("error", self.day("", "revise G-1 6 Мой план")["2"])
        self.day("revise G-1 24 Сначала собрать команду")
        self.assertEqual(self.g["due"], 25)
        self.assertEqual(self.g["revisions"][0]["due"], 13)
        self.assertNotIn("worker", self.g["steps"]["1"])
        self.assertIn("error", self.day(AGREE)["1"])
        self.day("drop G-1 1")
        self.day(TASK)
        self.assertEqual(list(self.g["steps"]), ["2"])
        self.assertIn("error", self.day("", "", OFFER)["3"])

    def test_two_gifts_need_real_receipts_and_no_automatic_charges(self):
        self.day(core.FOUND)
        self.day("goal fund O-1 3 12 Оплатить оборудование")
        self.day("step G-1 donate O-1 1")
        self.day("step G-1 donate O-1 2", OFFER)
        self.day("agree G-1 1 2", "", "offer G-1 2")
        self.day("agree G-1 2 3")
        self.assertEqual(self.data["groups"]["O-1"]["balance"], 0)
        self.day("", "join O-1")  # Mandatory membership fees never count as a gift.
        self.assertEqual(self.g["value"], 0)
        self.s["people"]["3"]["coins"] = 0
        r = self.day("", "give O-1 1", "give O-1 2")
        self.assertIn("error", r["3"])
        self.assertEqual(self.g["value"], 1)
        self.day("", "", "give O-1 2")
        self.assertEqual(self.data["groups"]["O-1"]["balance"], 4)
        self.assertEqual(self.plans["archive"][-1]["value"], 3)

    def test_no_consent_to_donate_from_client_without_explicit_setting(self):
        self.day(core.FOUND)
        self.day(TEAM)
        self.day("step G-1 donate O-1 3")

        def choice(enabled, money):
            cfg = dict(core.CFG, future=enabled, society_pay=money)
            return resident.social_parts(self.s, None, cfg, "work", None, dict(civic=OFFER))

        self.assertFalse(choice(True, False))
        self.assertFalse(choice(False, True))
        self.assertEqual(choice(True, True), {"civic": OFFER})
        del self.s["future"]["rules"]["society"]["plans"]
        self.assertFalse(choice(True, True))

    def test_plan_comparison_client_context_and_absence(self):
        self.send(1, "work /plan work /civic " + TEAM)
        self.send(2, "work /plan work")
        self.send(3, "work /plan work")
        self.close()
        self.send(1, "study refiner")
        self.send(3, "work")
        self.close()
        rows = self.plans["reviews"]
        self.assertEqual([rows[str(i)]["status"] for i in (1, 2, 3)], ["changed", "missed", "followed"])
        self.assertEqual(rows["3"]["made"]["ore"], 3)
        before = deepcopy(self.s)
        ctx = resident.public_context(self.s, "1", dict(core.CFG, future=True))
        self.assertEqual(list(ctx["plans"]["reviews"]), ["1"])
        self.assertIn("G-1", ctx["plans"]["goals"])
        self.assertEqual(before, self.s)

    def test_departure_before_completion_and_no_ghost_consent(self):
        self.mining()
        self.send(3, "leave")
        self.close()
        self.assertNotIn("worker", self.g["steps"]["1"])
        self.assertNotIn("3", self.plans["reviews"])
        self.send(1, "leave")
        self.close()
        self.assertEqual(self.plans["archive"][-1]["status"], "departed")
        self.assertFalse(self.plans["goals"])

    def test_idea_link_expiry_and_invalid_input_preserve_move(self):
        self.send(1, "work /idea new Общая школа")
        self.close()
        self.day("goal team 6 from I-1 Подготовить классы")
        self.assertEqual(self.g["idea"], "I-1")
        self.assertIn("error", self.day("step G-1 supply ore 2 after 1")["1"])
        self.assertIn("error", self.day("goal team 6 Второй план")["1"])
        for bad in ("offer G-1 0", "step G-1 donate O-1 0", "goal team 7 План", "goal team 6 user.com",
                    "goal team 6 <b>", "revise G-1 6 " + "А"*121, "goal team 6 22", "agree G-1 1 0", None):
            self.assertFalse(society.valid_civic(bad), bad)
        self.assertIn("error", self.day("goal team 6 <x>")["1"])
        self.assertEqual(self.s["history"][-1]["actions"]["1"], "work")
        for _ in range(3):
            self.day("")
        self.assertEqual(self.plans["archive"][-1]["status"], "expired")

    def test_trends_need_repeated_loss_and_net_decline(self):
        self.s["stock"].update(wood=4, energy=0, metal=1)
        self.s["history"] = [dict(change=dict(wood=-2, energy=e, metal=m))
                             for e, m in [(0, -1), (-5, -1), (0, 3)]]
        needs = city_needs.outlook(self.s)
        self.assertEqual(needs["pressure"], {"wood": dict(stock=4, lost=6, shifts=3)})
        self.assertIn("forester", [r["role"] for r in needs["routes"]["wood"]])

    def test_new_fund_cannot_be_guessed(self):
        rows = self.day(core.FOUND, "goal fund O-1 6 12 Оборудование")
        self.assertIn("error", rows["2"])
        self.assertFalse(self.plans["goals"])
        self.assertEqual(self.day(None, "goal fund O-1 6 12 Оборудование")["2"]["status"], "opened")

    def test_two_factories_work_on_successive_shifts(self):
        self.s["people"]["3"].update(role="refiner", skills=["refiner"])
        self.s["people"]["4"].update(role="chipmaker", skills=["chipmaker"])
        self.s["stock"].update(quartz=12, silicon=0, chips=0)
        self.day(TEAM)
        self.day("step G-1 supply silicon 2")
        self.day("step G-1 supply chips 1 after 1", None, OFFER)
        self.day(AGREE, None, None, "offer G-1 2")
        self.day("agree G-1 2 4", None, "", "")
        self.assertEqual(self.g["value"], 1)
        self.assertEqual(self.s["stock"]["chips"], 0)
        self.day("", None, None, "")
        result = self.plans["archive"][-1]
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["steps"]["2"]["contributions"], {"4": 1})
        self.assertEqual(self.s["stock"]["chips"], 2)

    def test_port_import_counts_only_after_success_and_finished_site_cannot_be_claimed(self):
        self.send(1, "design F1 port")
        self.close()
        self.send(2, "vote F1 yes /civic " + TEAM)
        self.send(3, "vote F1 yes")
        self.send(4, "vote F1 yes")
        self.close()
        self.day("", "step G-1 build F1 1")
        self.day("", "step G-1 supply chips 1")
        self.day("", "offer G-1 2", OFFER)
        self.day("", "agree G-1 1 3")
        for _ in range(3):
            self.send(1, "build F1")
            self.close()
        task = self.g["steps"]["1"]
        self.assertTrue(task["unavailable"])
        self.assertNotIn("worker", task)
        self.assertEqual(task["progress"], 0)
        port = next(item for item in self.plans["needs"]["routes"]["chips"] if item.get("plot") == "F1")
        self.assertIn("wood", port["exports"])
        self.assertNotIn("chips", port["exports"])
        self.day("", "offer G-1 2")
        self.send(2, "trade F1 wood chips")
        self.close()
        self.assertEqual(self.g["steps"]["2"]["contributions"], {"2": 1})
        self.assertEqual(self.plans["reviews"]["2"]["made"], {"chips": 1})

    def test_vote_chain_and_paid_stages(self):
        self.s["stock"].update(metal=3, chips=0, silicon=0, quartz=4)
        self.send(2, "propose producer F2 Телецентр")
        needs = self.plans["needs"]
        self.assertEqual(needs["shortage"], {})
        self.assertEqual(needs["including_votes"], {"chips": 1})
        self.assertEqual(needs["routes"]["chips"][0]["missing"], {"silicon": 2})
        self.assertEqual(needs["routes"]["silicon"][0]["role"], "refiner")
        self.assertEqual(needs["routes"]["chips"][0]["ready"], 0)
        self.assertEqual(needs["routes"]["silicon"][0]["missing"], {})
        self.assertIn("микрочипы", city.board(self.s).lower())
        project = self.s["initiatives"]["F2"]
        project["ballot"]["state"] = "passed"
        project["progress"] = 1
        project["stages"][0]["cost"] = {"wood": 900}
        needs = city_needs.outlook(self.s)
        self.assertEqual(needs["shortage"], {"chips": 1})
        self.assertEqual(needs["sites"]["F2"]["remaining"]["wood"], 2)

    def test_shared_stock_and_alternative_routes_stop_at_cycles(self):
        self.send(2, "propose producer F2 Телецентр")
        project = self.s["initiatives"]["F2"]
        project["ballot"]["state"] = "passed"
        self.s["initiatives"]["F3"] = deepcopy(project)
        self.s["stock"].update(chips=1, silicon=0, metal=4, quartz=4)
        self.s["recipes"]["circle"] = dict(inputs={"chips": 1}, outputs={"silicon": 1})
        self.s["jobs"]["circle"] = "Цикл"
        needs = city_needs.outlook(self.s)
        self.assertEqual(needs["shortage"], {"chips": 1})
        self.assertFalse(any(row["missing"] for row in needs["sites"].values()))
        self.s["stock"]["chips"] = 0
        routes = city_needs.outlook(self.s)["routes"]
        self.assertEqual(set(routes), {"chips", "silicon"})
        self.assertEqual(len(routes["silicon"]), 2)

    def test_real_build_and_site_completion(self):
        self.send(1, "propose fisher F1 Южный порт")
        self.close()
        self.send(2, "vote F1 yes /civic goal site F1 12 Новый причал")
        self.send(3, "vote F1 yes")
        self.send(4, "vote F1 yes")
        self.close()
        self.day("", "step G-1 build F1 3")
        self.day(OFFER)
        self.day("", "agree G-1 1 1")
        for i in range(3):
            self.send(1, "build F1")
            self.close()
            if not i:
                self.assertEqual(self.g["steps"]["1"]["progress"], 3)
                self.assertEqual(self.g["value"], 3)
        self.assertEqual(self.plans["archive"][-1]["value"], 9)
        self.assertEqual(self.plans["archive"][-1]["status"], "completed")

    def test_fund_disappears_or_site_replaced(self):
        self.day(core.FOUND)
        self.day("goal fund O-1 20 24 Оснащение")
        self.day("quit O-1")
        self.assertEqual(self.plans["archive"][-1]["status"], "unavailable")
        self.send(2, "propose producer F2 Телецентр")
        self.close()
        self.day("goal site F2 12 Студия")
        self.s["initiatives"]["F2"]["opened"] += 1
        self.day("")
        self.assertEqual(self.plans["archive"][-1]["status"], "unavailable")

    def test_blocked_worker_and_personal_production(self):
        self.mining()
        self.s["people"]["4"].update(role="miner", skills=["miner"])
        self.s["stock"]["energy"] = 0
        for p in self.s["people"].values():
            if p["role"] == "engineer":
                p["role"] = "teacher"
        self.day("", "", "", "")
        self.assertEqual(self.g["steps"]["1"]["progress"], 0)
        self.assertIn("blocked", self.plans["reviews"]["3"])
        self.s["stock"]["energy"] = 2
        self.s["people"]["3"]["staff"] = False
        self.day("", "", "", "")
        self.assertEqual(self.g["steps"]["1"]["progress"], 1)
        self.assertEqual(self.plans["reviews"]["3"]["made"]["ore"], 1)

    def test_stock_score_and_last_shift(self):
        self.s["stock"]["silicon"] = 0
        self.day("goal stock silicon 2 6 В запас", "goal metric tension 0 6 Мир")
        for _ in range(5):
            self.day("")
        self.s["stock"]["silicon"] = 2
        self.day("")
        self.assertEqual([x["status"] for x in self.plans["archive"]], ["completed", "expired"])
        self.assertIn("error", self.day("goal metric tension 99 6 Мир")["1"])
        self.assertIn("error", self.day("goal stock unknown 3 6 Мир")["1"])

    def test_unserved_request_and_forecast_do_not_claim_or_spend(self):
        self.day("request clinic Нужен врач", TEAM)
        self.assertEqual(self.plans["needs"]["unserved"], {"C-1": "health"})
        self.send(2, "work /civic step G-1 supply chips 1")
        self.send(1, "work /civic found health open 0 0 6 Врачи | Помощь жителям")
        before = deepcopy(self.s)
        city.forecast(self.s)
        self.assertEqual(before, self.s)
        self.close()
        self.assertFalse(self.plans["needs"]["unserved"])
        self.assertIn("chips", self.plans["needs"]["routes"])

    def test_old_snapshot_with_pending_and_repeated_boundary(self):
        self.send(2, "work /plan work /civic request clinic Вызов")
        del self.data["plans"]
        before = deepcopy(self.s)
        city.advance(self.s, [], "sync", core.NOW)
        self.assertEqual(self.s["claimed"], before["claimed"])
        self.assertEqual(self.data["pending"], before["society"]["pending"])
        self.assertEqual(self.s["planning"], before["planning"])
        self.send(1, "work /civic " + TEAM)
        due = self.s["clock"]["next_boundary"]
        city.advance(self.s, [], "tick", due)
        saved = json.dumps(self.s, sort_keys=True)
        city.advance(self.s, [], "tick", due)
        self.assertEqual(saved, json.dumps(self.s, sort_keys=True))
        self.assertEqual(len(self.data["requests"]), 1)
        self.assertEqual(len(self.plans["goals"]), 1)
