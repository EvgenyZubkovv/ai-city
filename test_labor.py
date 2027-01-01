"""All offers, consent and shifts arrive through the public command parser."""
from copy import deepcopy
import unittest

import city
import city_needs
import labor
import test_society as core


class LaborTest(unittest.TestCase):
    setUp = core.SocietyTest.setUp
    send = core.SocietyTest.send
    close = core.SocietyTest.close

    def reject(self, uid, action):
        self.num += 1
        before = deepcopy(self.s)
        city.accept(self.s, [core.post(uid, action, self.s["turn"], self.num)])
        for k in ("people", "firms", "labor", "treasury", "claimed", "stock", "planning"):
            self.assertEqual(self.s[k], before[k], (action, k))

    def open(self):
        self.send(1, "open yard")
        self.close()
        self.market = self.s["labor"]
        self.yard = self.s["firms"]["yard"]

    def hire(self, wage=3):
        self.open()
        self.send(1, f"vacancy yard miner {wage} 3")
        self.close()
        self.send(3, "takejob J-1")
        self.close()

    def appoint(self):
        self.open()
        self.send(1, "delegate 2 3 6")
        self.reject(2, "manage M-1")
        self.close()
        self.reject(3, "manage M-1")
        self.reject(2, "vacancy yard miner 3 3")
        self.send(2, "manage M-1")
        self.close()
        self.send(2, "vacancy yard miner 3 6")
        self.close()

    def test_owner_learns_while_keeping_place_then_practices_once(self):
        self.open()
        s = self.s
        p = s["people"]["1"]
        initial = self.yard["revenue"]
        self.reject(1, "train builder")
        self.reject(1, "practice miner")
        self.send(1, "train miner /plan train miner")
        self.assertEqual(s["workplaces"]["assignments"]["1"], "teacher")
        self.assertEqual(p["role"], "builder")
        before = deepcopy(s)
        forecast = city.forecast(s)
        self.assertEqual(s, before)
        self.assertTrue(forecast["current"]["entries"]["1"]["student"])
        self.assertTrue(forecast["next"]["entries"]["1"]["student"])
        self.assertEqual(forecast["next"]["entries"]["1"]["role"], "miner")
        self.close()
        self.assertEqual(self.market["lessons"]["1"], {"miner": 1})
        self.assertEqual(self.yard["revenue"], initial)
        self.send(1, "work")
        self.close()
        self.assertEqual(self.yard["revenue"], initial + 5)
        self.assertNotIn("miner", p["skills"])
        self.send(1, "study miner /plan practice miner")
        self.assertEqual(self.close()["labor"]["1"]["level"], 2)
        self.assertFalse(self.market["lessons"])
        self.assertEqual(p["skills"], ["builder", "miner"])
        self.reject(1, "train miner")
        self.reject(1, "practice builder")
        self.send(1, "practice miner")
        self.assertEqual(s["workplaces"]["assignments"]["1"], "camp-mine")
        receipt = self.close()
        self.assertEqual(receipt["production"]["miner"]["made"], {"ore": 1, "quartz": 1})
        self.assertEqual(self.yard["revenue"], initial + 5)
        self.assertEqual((p["role"], p["level"], p["staff"], p["firm"]), ("builder", 2, True, "yard"))
        self.assertEqual(s["workplaces"]["assignments"]["1"], "firm-yard")

    def test_interleaved_lessons_and_legacy_primary_study(self):
        self.send(1, "train miner")
        self.close()
        self.send(1, "train farmer")
        self.close()
        self.assertEqual(self.s["labor"]["lessons"]["1"], dict(miner=1, farmer=1))
        self.send(1, "study farmer")
        self.close()
        self.assertEqual(self.s["people"]["1"]["level"], 1)
        self.reject(1, "train miner")
        self.send(1, "work")
        self.close()
        self.assertEqual(self.s["labor"]["lessons"]["1"], dict(miner=1))
        self.send(1, "train miner")
        self.close()
        self.assertEqual(self.s["people"]["1"]["skills"], ["builder", "farmer", "miner"])
        self.assertEqual(self.s["labor"]["lessons"], {})

    def test_migration_with_two_pending_moves_and_old_edition(self):
        s = self.s
        self.send(1, "work /life rest /say all Привет")
        self.send(2, "study farmer /plan work")
        s.pop("labor")
        s["rules"]["id"] = "21.0-0000000000000000"
        old = deepcopy(s)
        city.migrate(s)
        for key in ("people", "stock", "firms", "history", "claimed", "initiatives", "life", "treasury"):
            self.assertEqual(s[key], old[key])
        self.assertEqual(s["society"]["pending"], old["society"]["pending"])
        self.assertTrue(s["rules"]["id"].startswith("24.0-"))
        self.assertEqual(s["rules"]["updates"]["releases"][0]["editions"], ["24.0", "23.0", "22.0"])
        stable = deepcopy(s)
        city.migrate(s)
        self.assertEqual(s, stable)
        self.assertEqual(self.close()["moves"], old["claimed"])

    def test_invite_is_bounded_and_needs_consent(self):
        self.open()
        for bad in ["delegate 1 4 6", "delegate 999 3 6", "delegate 2 5 6", "delegate 2 4 5",
                    "vacancy yard producer 3 3", "vacancy yard miner 6 6", "vacancy yard miner 3 24",
                    "vacancy yard unknown 4 3", "train unknown", "practice teacher", "revoke M-1"]:
            self.reject(1, bad)
        self.reject(3, "delegate 2 3 6")
        self.send(1, "delegate 2 4 6")
        self.close()
        self.reject(1, "delegate 3 4 6")
        self.reject(3, "revoke M-1")
        for _ in range(labor.WAIT):
            self.close()
        self.reject(2, "manage M-1")
        self.assertFalse(self.market["managers"])

    def test_manager_cannot_self_deal_or_exceed_mandate(self):
        self.appoint()
        self.reject(2, "vacancy yard miner 4 3")
        self.reject(2, "vacancy yard miner 5 3")
        self.reject(2, "close")
        self.reject(2, "expand")
        self.reject(3, "vacancy yard teacher 3 6")
        self.reject(4, "takejob J-1")
        self.s["people"]["2"]["skills"].append("miner")
        self.s["people"]["1"]["skills"].append("miner")
        self.reject(2, "takejob J-1")
        self.reject(1, "takejob J-1")
        self.send(3, "takejob J-1 /plan shift J-1")
        self.close()
        self.reject(2, "endjob J-1")
        self.reject(4, "shift J-1")
        self.send(3, "shift J-1")
        wallets = {u: p["coins"] for u, p in self.s["people"].items()}
        before = self.yard.copy()
        row = self.close()
        shift = row["labor"]["3"]
        self.assertEqual((shift["wage"], shift["fee"], shift["dividend"]), (3, 1, 1))
        self.assertEqual(self.yard["revenue"] - before["revenue"], 5)
        self.assertEqual(self.yard["dividends"] - before["dividends"], 1)
        for uid, income in (("1", 1), ("2", 1), ("3", 3)):
            self.assertEqual(self.s["people"][uid]["coins"] - wallets[uid], income)
        self.send(2, "vacancy yard teacher 3 6")
        self.close()
        self.send(1, "revoke M-1")
        self.assertEqual(list(self.market["jobs"]), ["J-1"])
        self.reject(2, "vacancy yard teacher 3 6")
        self.send(3, "shift J-1")
        shift = self.close()["labor"]["3"]
        self.assertEqual((shift["wage"], shift["fee"], shift["dividend"]), (3, 0, 2))

    def test_slot_reserved_once_and_expires_on_time(self):
        self.open()
        self.send(1, "vacancy yard miner 5 3")
        self.reject(3, "takejob J-1")
        self.assertEqual(city.hiring(self.s, "yard"), 1)
        self.close()
        self.send(1, "vacancy yard miner 3 3")
        self.reject(9, "apply yard")
        self.close()
        self.reject(1, "vacancy yard miner 4 3")
        self.s["people"]["4"]["skills"].append("miner")
        self.send(3, "takejob J-1")
        self.reject(4, "takejob J-1")
        self.assertEqual(city.hiring(self.s, "yard"), 0)
        self.close()
        self.reject(3, "takejob J-2")
        self.send(3, "shift J-1")
        self.assertEqual(self.close()["labor"]["3"]["dividend"], 0)
        self.close()
        self.assertEqual(city.hiring(self.s, "yard"), 1)
        self.send(3, "shift J-1")
        self.close()
        self.assertEqual(city.hiring(self.s, "yard"), 2)
        self.reject(3, "shift J-1")

    def test_no_double_order_on_races_and_replay(self):
        self.hire(4)
        self.assertEqual(self.yard["revenue"], 5)  # Only the initial opening.
        self.send(3, "shift J-1")
        self.reject(1, "close")
        self.reject(1, "endjob J-1")
        self.reject(1, "leave")
        self.reject(3, "work")
        self.assertEqual(self.s["workplaces"]["assignments"]["3"], "firm-yard")
        city.migrate(self.s)
        expected = city.forecast(self.s)["current"]
        self.assertEqual(expected["entries"]["3"]["role"], "miner")
        row = self.close()
        self.assertEqual(self.s["stock"], expected["end"])
        self.assertEqual(row["production"]["miner"]["completed"], 1)
        self.assertEqual(self.yard["revenue"], 10)
        self.assertEqual(self.market["jobs"]["J-1"]["paid"], 1)
        self.send(1, "endjob J-1")
        self.reject(3, "shift J-1")
        self.close()
        self.assertEqual(self.yard["revenue"], 10)

    def test_blocked_contract_no_pay_no_debit_no_bonus(self):
        self.open()
        self.s["people"]["3"]["skills"].append("chipmaker")
        self.send(1, "vacancy yard chipmaker 4 3")
        self.close()
        self.send(3, "takejob J-1 /plan shift J-1")
        f = city.forecast(self.s)["next"]
        self.assertTrue(f["entries"]["3"]["blocked"])
        self.close()
        wallets = [self.s["people"][u]["coins"] for u in "13"]
        self.send(3, "shift J-1")
        row = self.close()
        self.assertFalse(row["labor"]["3"]["worked"])
        self.assertNotIn("wage", row["labor"]["3"])
        self.assertEqual(row["production"]["chipmaker"]["blocked"], 1)
        self.assertEqual(self.yard["revenue"], 5)
        self.assertEqual([self.s["people"][u]["coins"] for u in "13"], wallets)
        self.assertEqual(self.s["stock"]["metal"], 60)

    def test_departures_and_reopened_firm_do_not_inherit_contracts(self):
        self.appoint()
        self.send(3, "takejob J-1")
        self.close()
        self.send(2, "leave")
        self.assertFalse(self.market["managers"])
        self.assertIn("J-1", self.market["jobs"])
        self.send(3, "leave")
        self.assertFalse(self.market["jobs"])
        self.close()
        self.send(1, "vacancy yard miner 4 3")
        self.close()
        self.send(1, "close")
        self.close()
        self.send(1, "open yard")
        self.close()
        self.assertFalse(self.market["jobs"])
        self.assertEqual(self.market["next_job"], 3)
        self.assertEqual(city.hiring(self.s, "yard"), 2)

    def test_analysis_uses_diplomas_materials_and_free_coast_without_spending(self):
        self.open()
        self.send(1, "propose producer F2 Телецентр")
        old = deepcopy(self.s)
        needs = city_needs.outlook(self.s)
        report = city_needs.analyze(self.s, needs)
        self.assertEqual(self.s, old)
        self.assertEqual(needs["routes"]["chips"][0]["can_train"], 4)
        self.assertTrue(report["roles"]["chipmaker"]["shortage"])
        self.assertEqual(report["choices"]["chips"]["production"][0]["missing"], {"silicon": 2})
        trade = report["choices"]["chips"]["trade"]
        self.assertEqual(trade["exports"]["wood"], 4)
        self.assertNotIn("chips", trade["exports"])
        self.assertEqual(trade["build"]["cost"], {"wood": 9, "energy": 5})
        self.assertEqual(trade["build"]["work"], 9)
        for item in (trade["build"], report["choices"]["chips"]["workshop"]):
            clone = deepcopy(self.s)
            self.assertTrue(city.process(clone, "3", "Test", item["command"]))
        self.send(3, "train chipmaker")
        self.close()
        self.send(3, "train chipmaker")
        self.close()
        stats = self.s["labor"]["analysis"]["roles"]["chipmaker"]
        self.assertEqual((stats["active"], stats["secondary"]), (1, 1))
        self.assertNotIn("shortage", stats)
        self.assertIn("Биржа труда", city.board(self.s))

    def test_owner_lesson_advances_real_team_step_once(self):
        self.open()
        for verb in ("goal team 12 Общая мастерская", "step G-1 learn refiner", "offer G-1 1"):
            self.send(1, "work /civic " + verb)
            self.close()
        plans = self.s["society"]["plans"]
        self.send(1, "train refiner")
        self.close()
        self.assertEqual(plans["goals"]["G-1"]["steps"]["1"]["progress"], 0)
        self.send(1, "train refiner")
        self.close()
        self.assertEqual(plans["archive"][-1]["status"], "completed")
        self.assertEqual(self.s["people"]["1"]["firm"], "yard")

    def test_real_role_tax_and_subsidy_after_return_to_primary_role(self):
        self.open()
        s = self.s
        s["people"]["3"]["skills"].append("farmer")
        self.send(1, "vacancy yard farmer 5 3")
        self.close()
        self.send(3, "takejob J-1")
        self.close()
        s["treasury"].update(earned={"3": 15}, fees=4)
        s["laws"]["active"]["subsidy"] = dict(id="L-1", kind="subsidy", name="Поле", role="farmer",
                                               author="2", remaining=4, ends=s["turn"] + 3)
        city.migrate(s)
        before = s["people"]["3"]["coins"]
        self.send(3, "shift J-1")
        row = self.close()
        self.assertEqual(s["people"]["3"]["role"], "miner")
        self.assertEqual(row["laws"]["L-1"]["uid"], "3")
        self.assertEqual(row["treasury"]["payers"]["3"], 1)
        self.assertEqual(s["people"]["3"]["coins"], before + 5)
        self.assertNotIn("miner", row["production"])

    def test_multiple_firms_cannot_share_manager_or_reclaim_expired_offer(self):
        self.open()
        self.send(3, "open pit")
        self.send(1, "delegate 4 3 6")
        self.close()
        self.send(3, "delegate 4 4 12")
        self.send(4, "manage M-1")
        self.close()
        self.reject(4, "manage M-2")
        self.reject(4, "vacancy pit farmer 4 6")
        self.send(1, "revoke M-1")
        self.send(4, "manage M-2")
        self.close()
        self.reject(4, "vacancy yard farmer 3 6")
        self.send(4, "vacancy pit teacher 4 6")
        self.close()
        for _ in range(labor.WAIT):
            self.close()
        self.reject(4, "endjob J-1")
        self.assertEqual(city.hiring(self.s, "pit"), 2)

    def test_orders_and_shortages_trigger_advice_without_a_project(self):
        self.send(1, "request chips 2 3")
        data = self.s["labor"]
        self.assertEqual(data["analysis"]["choices"]["chips"]["orders"], 2)
        self.s["people"]["3"]["skills"].append("chipmaker")
        self.send(3, "practice chipmaker")
        self.close()
        self.assertEqual(data["analysis"]["choices"]["silicon"]["blocked"], 2)
        self.assertEqual(data["analysis"]["choices"]["chips"]["production"][0]["available"], 1)
        self.assertEqual(self.s["market"]["orders"]["1"]["remaining"], 2)

    def test_worker_may_end_contract_while_retraining(self):
        self.hire()
        self.send(3, "study teacher")
        self.close()
        self.reject(3, "shift J-1")
        self.send(3, "endjob J-1")
        self.close()
        self.assertEqual(self.s["people"]["3"]["level"], 1)
        self.assertFalse(self.market["jobs"])

    def test_pending_manager_cannot_sign_own_contract_or_retire_accepted_shift(self):
        self.open()
        self.send(1, "delegate 3 4 12")
        self.close()
        self.send(1, "vacancy yard miner 4 3")
        self.close()
        self.send(3, "takejob J-1")
        self.close()
        self.reject(3, "manage M-1")
        self.send(3, "endjob J-1")
        self.close()
        self.assertEqual(city.hiring(self.s, "yard"), 2)
