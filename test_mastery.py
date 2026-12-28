"""Offline checks for the endless Mastery Path."""
from copy import deepcopy
import json
from types import SimpleNamespace
import unittest

import city
import mastery
import resident
from test_city import post

NOW = "2026-01-01T10:00:00Z"


class MasteryTest(unittest.TestCase):
    def setUp(self):
        self.s = city.new_city()
        self.s["stock"].update(food=500, wood=500, energy=500,
                               ore=50, quartz=50, silicon=50, metal=50, chips=50, tools=50)
        self.serial = 0

    def add(self, uid, role="baker", coins=0, **kwargs):
        p = city.person(f"Tester-{uid}", role, local=False, **kwargs)
        p["coins"] = coins
        self.s["people"][str(uid)] = p
        return p

    def isolate(self):
        for p in self.s["people"].values():
            p["local"] = False

    def send(self, uid, action, accepted=True):
        self.serial += 1
        city.accept(self.s, [post(uid, action, self.s["turn"], self.serial)])
        self.assertEqual(self.s["claimed"].get(str(uid)) == self.serial, accepted, action)

    def close(self):
        city.resolve(self.s, NOW)
        self.assertGreaterEqual(min(self.s["stock"].values()), 0)
        return self.s["history"][-1]

    def test_thresholds_are_integer_and_unbounded(self):
        self.assertEqual([mastery.need(i) for i in (1, 2, 3, 5, 10)],
                         [24, 28, 32, 40, 62])
        self.assertEqual(mastery.total_for_level(2), 24)
        self.assertEqual(mastery.total_for_level(11), 424)
        self.assertEqual(mastery.total_for_level(51), 6936)
        self.assertGreater(mastery.total_for_level(499), mastery.total_for_level(100))

    def test_migration_preserves_everything_and_is_idempotent(self):
        p = self.add(42, "baker", coins=6)
        old_fields = ("xp", "mastery_level", "talent_points", "talents", "xp_once", "streak")
        for person in self.s["people"].values():
            for field in old_fields:
                person.pop(field, None)
        self.s.pop("mastery_firsts", None)
        self.s.pop("mastery_crown", None)
        before = deepcopy(self.s)
        mastery.migrate(self.s)
        for key in ("people", "stock", "claimed", "history"):
            if key == "people":
                for uid, person in self.s["people"].items():
                    for field in old_fields:
                        self.assertNotEqual(person[field], None)
                    self.assertEqual(person["name"], before["people"][uid]["name"])
            else:
                self.assertEqual(self.s[key], before[key], key)
        self.assertEqual(p["xp"], 0)
        self.assertEqual(p["mastery_level"], 1)
        self.assertEqual(p["talent_points"], 0)
        self.assertEqual(p["talents"], {})
        self.assertEqual(p["streak"], 0)
        self.assertEqual(p["xp_once"], {"diploma:baker": 0})
        self.assertEqual(self.s["mastery_firsts"], {})
        self.assertEqual(self.s["mastery_crown"], "")
        once = deepcopy(self.s)
        mastery.migrate(self.s)
        self.assertEqual(self.s, once)

    def test_first_work_firsts_and_repeated_work(self):
        p = self.add(1)
        self.send(1, "work")
        first = self.close()
        self.assertEqual(p["coins"], 3)
        self.assertEqual(p["xp"], 10)
        self.assertEqual(first["mastery"]["1"]["sources"], {
            "production": 2, "first_achievement": 5, "first_product": 3})
        self.assertEqual(self.s["mastery_firsts"]["product:food"]["uid"], "1")
        self.assertEqual(self.s["mastery_crown"], "1")
        self.send(1, "work")
        second = self.close()
        self.assertEqual(p["xp"], 12)
        self.assertEqual(p["coins"], 6)
        self.assertEqual(second["mastery"]["1"]["xp"], 2)
        self.assertEqual(second["mastery"]["1"]["sources"], {"production": 2})
        self.assertNotIn("_mastery_events", self.s)
        self.assertNotIn("_mastery_deficit", self.s)

    def test_newcomer_join_gets_diploma_and_first_achievement(self):
        self.send(99, "join baker")
        p = self.s["people"]["99"]
        self.close()
        self.assertEqual((p["xp"], p["coins"], p["mastery_level"]), (18, 3, 1))
        self.assertEqual(self.s["mastery_firsts"]["diploma:baker"]["uid"], "99")
        self.assertEqual(self.s["mastery_firsts"]["product:food"]["uid"], "99")

    def test_local_residents_do_not_get_mastery(self):
        before = {uid: deepcopy(p) for uid, p in self.s["people"].items()}
        self.close()
        for uid, p in self.s["people"].items():
            self.assertEqual(p["xp"], 0)
            self.assertEqual(p["talent_points"], 0)
            self.assertEqual(p["talents"], {})
            self.assertEqual(p["streak"], 0)
        self.assertEqual(self.s["mastery_firsts"], {})
        self.assertEqual(self.s["mastery_crown"], "")
        self.assertNotIn("mastery", self.s["history"][-1])
        self.assertEqual(before.keys(), self.s["people"].keys())

    def test_complex_recipe_and_shortage_bonus(self):
        p = self.add(1, "smelter")
        p["xp_once"].update({"product:metal": 0})
        self.s["history"] = [{"turn": 0, "production": {"baker": {"missing": {"energy": 1}}}}]
        self.send(1, "work")
        event = self.close()
        self.assertEqual(event["mastery"]["1"]["xp"], 3)  # 1 + ore + energy
        self.assertNotIn("shortage", event["mastery"]["1"]["sources"])
        self.s["people"]["1"]["xp_once"].pop("product:metal")
        # The previous event reported missing energy; producing it gives one extra XP.
        self.s["history"][-1] = {"turn": 1, "production": {"baker": {"missing": {"energy": 1}}}}
        q = self.add(2, "engineer")
        q["xp_once"]["product:energy"] = 0
        self.send(2, "work")
        event = self.close()
        self.assertEqual(event["mastery"]["2"]["sources"], {"production": 1, "shortage": 1})
        self.assertEqual(q["xp"], 2)

    def test_lesson_diploma_and_teacher_experience(self):
        student = self.add(1, "", level=0, staff=False)
        self.send(1, "study baker")
        self.close()
        self.assertEqual(student["level"], 1)
        self.assertEqual(student["xp"], 1)
        self.assertEqual(student["coins"], 1)
        self.send(1, "work")
        event = self.close()
        self.assertEqual(student["level"], 2)
        self.assertEqual(student["xp"], 10)
        self.assertEqual(event["mastery"]["1"]["xp"], 9)
        self.assertEqual(event["mastery"]["1"]["sources"],
                         {"lesson": 1, "diploma": 3, "first_achievement": 5})
        self.assertIn("diploma:baker", student["xp_once"])

    def test_talents_learn_teach_xp_and_coin_are_small(self):
        self.isolate()
        teacher = self.add(1, "teacher")
        teacher["talents"] = {"teach": 25, "xp": 20, "coin": 20}
        teacher["talent_meter"] = {"coin": 750}
        student = self.add(2, "", level=0, staff=False)
        student["talents"] = {"learn": 20}
        self.send(1, "work")
        self.send(2, "study baker")
        event = self.close()
        self.assertEqual(teacher["coins"], 4)  # 3 salary + 1 coin talent
        self.assertEqual(event["mastery"]["1"]["sources"],
                         {"work": 1, "teaching": 1, "talent_xp": 1})
        self.assertEqual(event["mastery"]["1"]["coins_from_coin_talent"], 1)
        self.assertEqual(student["coins"], 2)  # 1 stipend + 1 from mentor
        self.assertEqual(event["mastery"]["2"]["sources"], {"lesson": 1, "talent_learn": 1})
        self.assertEqual(event["mastery"]["2"]["coins_from_mentor"], 1)

    def test_talent_choice_takes_turn_and_does_not_produce(self):
        p = self.add(1, coins=3)
        p["xp_once"]["product:food"] = 0
        p["talent_points"] = 1
        self.send(1, "talent hands")
        self.assertEqual((p["talents"], p["talent_points"], p["action"]), ({"hands": 1}, 0, "talent hands"))
        event = self.close()
        self.assertEqual(p["coins"], 3)
        self.assertEqual(p["xp"], 0)
        self.assertEqual(p["streak"], 0)
        self.assertNotIn("mastery", event)
        self.assertNotIn("baker", event["production"])
        self.send(1, "talent coin", False)
        self.send(1, "talent nonsense", False)

    def test_hands_rank_threshold_and_multi_output_first_product(self):
        p = self.add(1)
        p["xp_once"]["product:food"] = 0
        p["talents"] = {"hands": 19}
        self.send(1, "work")
        event = self.close()
        self.assertEqual(event["production"]["baker"]["made"], {"food": 4})
        p["talents"]["hands"] = 20
        self.send(1, "work")
        event = self.close()
        self.assertEqual(event["production"]["baker"]["made"], {"food": 5})
        self.assertEqual(p["coins"], 6)
        self.s["people"].pop("1")
        miner = self.add(2, "miner")
        miner["xp_once"].update({"product:ore": 0, "product:quartz": 0})
        miner["talents"] = {"hands": 20}
        self.send(2, "work")
        event = self.close()
        self.assertEqual(event["production"]["miner"]["made"], {"ore": 4, "quartz": 2})

    def test_hands_also_helps_basic_professions_after_half_output(self):
        self.isolate()
        p = self.add(1, "engineer")
        p["xp_once"]["product:energy"] = 0
        p["talents"] = {"hands": 20}
        self.send(1, "work")
        event = self.close()
        self.assertEqual(p["detail"], "Энергия +9")
        self.assertEqual(event["mastery"]["1"]["sources"], {"production": 1})
        p["staff"] = False
        self.send(1, "work")
        self.close()
        self.assertEqual(p["detail"], "Энергия +5")

    def test_back_adds_progress_but_not_extra_salary_or_equipment_cost(self):
        self.isolate()
        p = self.add(1, "builder")
        p["talents"] = {"back": 20}
        self.send(1, "work")
        event = self.close()
        self.assertEqual(self.s["progress"], 4)
        self.assertEqual(p["coins"], 3)
        self.assertEqual(event["mastery"]["1"]["sources"], {"construction": 4})
        self.assertEqual(p["xp"], 4)
        # No input means no progress even with a talent.
        self.s["stock"]["wood"] = 0
        self.send(1, "work")
        before = p["xp"]
        self.close()
        self.assertEqual(self.s["progress"], 4)
        self.assertEqual(p["xp"], before)
        self.assertIn("Стройка ждёт припасов", p["detail"])

    def test_coin_xp_streak_and_missing_shift(self):
        self.isolate()
        p = self.add(1, "engineer")
        p["xp_once"]["product:energy"] = 0
        p["talents"] = {"coin": 19, "xp": 19}
        self.send(1, "work")
        event = self.close()
        self.assertEqual(p["coins"], 3)
        self.assertEqual(event["mastery"]["1"]["xp"], 1)
        p["talents"] = {"coin": 20, "xp": 20}
        for _ in range(4):
            self.send(1, "work")
            event = self.close()
        self.assertEqual(p["streak"], 5)
        self.assertEqual(p["coins"], 5 * 3 + 1 - 1, p)  # One extra coin paid, one withheld.
        self.assertEqual(self.s["treasury"]["earned"]["1"], 16)
        self.assertEqual(self.s["treasury"]["taxes"], 1)
        self.assertEqual(event["mastery"]["1"]["sources"],
                         {"production": 1, "talent_xp": 1, "streak": 2})
        self.assertEqual(event["mastery"]["1"]["coins_from_coin_talent"], 1)
        saved_xp = p["xp"]
        self.close()  # no action: inactive, no loss
        self.assertEqual(p["streak"], 0)
        self.assertEqual(p["xp"], saved_xp)

    def test_open_expand_and_private_orders(self):
        self.isolate()
        owner = self.add(1, "baker", coins=6)
        owner["xp_once"]["product:food"] = 0
        self.send(1, "open bakery")
        event = self.close()
        self.assertEqual(owner["firm"], "bakery")
        self.assertEqual(owner["coins"], 5)
        self.assertEqual(event["mastery"]["1"]["sources"],
                         {"production": 2, "open_firm": 5, "private_order": 1})
        self.send(1, "expand")
        event = self.close()
        self.assertEqual(self.s["firms"]["bakery"]["size"], 4)
        self.assertEqual(event["mastery"]["1"]["sources"],
                         {"production": 2, "private_order": 1})
        worker = self.add(2, "baker")
        worker["xp_once"]["product:food"] = 0
        self.send(2, "apply bakery")
        self.send(1, "work")
        event = self.close()
        self.assertEqual(event["mastery"]["1"]["sources"],
                         {"production": 2, "private_order": 1, "owner_order": 1})
        self.assertEqual(event["mastery"]["2"]["sources"],
                         {"production": 2, "private_order": 1})
        self.assertEqual(worker["coins"], 4)

    def test_crown_holds_tie_and_moves_on_strict_overtake(self):
        self.isolate()
        a = self.add(1, "engineer")
        b = self.add(2, "engineer")
        for p in (a, b):
            p["xp_once"]["product:energy"] = 0
        self.s["mastery_firsts"]["product:energy"] = {"uid": "1", "turn": 0}
        self.send(1, "work")
        self.send(2, "work")
        self.close()
        self.assertEqual((a["xp"], b["xp"], self.s["mastery_crown"]), (1, 1, ""))
        self.send(1, "work")
        self.send(2, "work")
        self.close()
        self.assertEqual((a["xp"], b["xp"], self.s["mastery_crown"]), (2, 2, ""))
        self.send(2, "work")
        self.close()
        self.assertEqual((a["xp"], b["xp"], self.s["mastery_crown"]), (2, 3, "2"))
        self.send(1, "work")
        self.close()
        self.assertEqual((a["xp"], b["xp"], self.s["mastery_crown"]), (3, 3, "2"))

    def test_professions_create_first_title_and_levels(self):
        self.isolate()
        p = self.add(1, "baker")
        p["coins"] = 0
        p["talent_points"] = 1
        p["xp"] = mastery.total_for_level(2) - 1
        self.send(1, "work")
        event = self.close()
        self.assertEqual(p["mastery_level"], 2)
        self.assertEqual(p["talent_points"], 2)
        self.assertEqual(self.s["mastery_firsts"]["level:2"]["uid"], "1")
        self.assertEqual(event["mastery"]["1"]["sources"]["production"], 2)
        self.send(1, "create miller Мельник energy food")
        event = self.close()
        self.assertIn("miller", p["skills"])
        self.assertEqual(event["mastery"]["1"]["sources"],
                         {"production": 2, "create_profession": 10, "diploma": 3, "first_achievement": 10})
        self.assertEqual(self.s["mastery_firsts"]["creator"]["uid"], "1")
        self.assertEqual(self.s["mastery_firsts"]["diploma:miller"]["uid"], "1")

    def test_public_project_rewards_and_no_double_stage_bonus(self):
        self.isolate()
        p1 = self.add(1, "builder", coins=12)
        p2 = self.add(2, "baker")
        self.send(1, "propose engineer F3")
        self.send(2, "work")
        self.close()
        self.assertEqual(self.s["initiatives"]["F3"]["ballot"]["state"], "open")
        self.send(2, "vote F3 yes")
        self.send(1, "work")
        event = self.close()
        self.assertEqual(event["decisions"]["F3"]["state"], "passed")
        self.assertIn("project_passed", event["mastery"]["1"]["sources"])
        self.assertIn("vote", event["mastery"]["2"]["sources"])
        for _ in range(3):
            self.send(1, "build F3")
            self.close()
        project = self.s["initiatives"]["F3"]
        self.assertEqual(project["completed"], self.s["turn"] - 1)
        self.assertEqual(project["stage_contributors"], {})
        event = self.s["history"][-1]
        self.assertEqual(event["mastery"]["1"]["sources"],
                         {"construction": 3, "stage_complete": 2,
                          "object_complete": 5, "first_achievement": 5})
        self.assertEqual(self.s["mastery_firsts"]["object"]["uid"], "1")
        self.assertEqual(p1["coins"], 12 - 6 + 3 + 9)
        self.assertEqual(p2["skills"], ["baker"])

    def test_blocked_rejected_and_empty_turns_give_no_xp(self):
        self.isolate()
        p = self.add(1)
        p["xp_once"]["product:food"] = 0
        self.s["stock"]["energy"] = 1
        # Local workers are inactive, so the baker spends the only energy and only one batch
        # is possible. A second external baker is blocked and gets nothing.
        q = self.add(2)
        q["xp_once"]["product:food"] = 0
        self.send(1, "work")
        self.send(2, "work")
        event = self.close()
        self.assertEqual(event["production"]["baker"]["completed"], 1)
        self.assertEqual(event["production"]["baker"]["blocked"], 1)
        self.assertGreater(p["xp"], 0)
        self.assertEqual(q["xp"], 0)
        self.assertEqual(q["coins"], 0)
        self.assertEqual(q["streak"], 0)
        before = deepcopy(q)
        self.send(2, "talent hands", False)
        self.close()
        self.assertEqual(q["xp"], before["xp"])
        self.assertEqual(q["coins"], 0)

    def test_high_level_bonus_has_diminishing_returns(self):
        p = self.add(1)
        p["xp_once"]["product:food"] = 0
        p["mastery_level"] = 100
        p["xp"] = mastery.total_for_level(100)
        p["talent_points"] = 99
        p["talents"] = {"hands": 99}
        self.send(1, "work")
        event = self.close()
        self.assertEqual(event["production"]["baker"]["made"], {"food": 5})
        self.assertEqual(mastery.output_bonus(p), 2)  # Includes carry from the previous batch.
        self.assertEqual(p["mastery_level"], 100)
        rate = mastery.rate(p, "hands")
        p["talents"]["hands"] = 100
        self.assertGreater(mastery.rate(p, "hands"), rate)
        self.assertLess(mastery.rate(p, "hands"), 2 * mastery.UNIT)

    def test_client_preview_accepts_talent_without_mutating_state(self):
        p = self.add(1)
        p["talent_points"] = 1
        before = deepcopy(self.s)
        gh = SimpleNamespace(uid="1", login="Tester-1")
        self.assertTrue(resident.allowed(self.s, gh, "talent back"))
        self.assertEqual(self.s, before)
        self.assertTrue(resident.allowed(self.s, gh, "work"))
        self.assertIn("talent hands", resident.rulebook.GUIDE)
        p["talent_points"] = 0
        self.assertFalse(resident.allowed(self.s, gh, "talent back"))

    def test_board_shows_progress_and_escaped_content_stays_static(self):
        p = self.add(1)
        p["xp"] = 23
        p["talent_points"] = 1
        p["talents"] = {"hands": 19}
        text = city.board(self.s)
        self.assertIn("## Дорога мастера", text)
        self.assertIn("Корона Первого мастера", text)
        self.assertIn("Золотые руки · ранг 19", text)
        self.assertIn("нераспределённых баллов 1", text)
        self.assertIn("До следующего", text)

    def test_report_is_json_serializable_and_once_keys_persist(self):
        p = self.add(1)
        self.send(1, "work")
        self.close()
        snapshot = json.loads(json.dumps(self.s))
        self.assertNotIn("_mastery_events", snapshot)
        p = snapshot["people"]["1"]
        self.assertEqual(p["xp"], 10)
        self.assertEqual(p["xp_once"]["product:food"], 1)
        self.assertEqual(snapshot["mastery_firsts"]["product:food"]["uid"], "1")
        self.assertEqual(snapshot["history"][-1]["mastery"]["1"]["sources"]["production"], 2)


    def test_completion_paid_to_absent_author_and_only_finisher_gets_title(self):
        self.add(1, coins=6)
        self.add(2, "builder")
        self.send(1, "design F1 port")
        self.send(2, "work")
        self.close()
        self.send(2, "vote F1 yes")
        self.close()
        for _ in range(3):
            self.send(2, "build F1")
            row = self.close()
        for uid in ("1", "2"):
            self.assertEqual(row["mastery"][uid]["sources"]["object_complete"], 5)
        self.assertEqual(self.s["mastery_firsts"]["object"]["uid"], "2")
        self.assertNotIn("mastery", self.close())

    def test_close_cannot_mentor_but_vote_can(self):
        teacher = self.add(1, "teacher", coins=6)
        teacher["talents"]["teach"] = 25
        self.add(3, "builder", coins=6)
        self.send(1, "open school")
        self.send(3, "propose builder F2")
        self.close()
        self.send(1, "vote F2 yes")
        self.send(2, "study baker")
        row = self.close()["mastery"]
        self.assertEqual(row["1"]["sources"]["teaching"], 1)
        self.assertEqual(row["2"]["coins_from_mentor"], 1)
        self.send(1, "close")
        self.send(2, "work")
        row = self.close()["mastery"]
        self.assertNotIn("1", row)
        self.assertNotIn("coins_from_mentor", row["2"])

    def test_one_mentor_per_student_and_one_student_per_mentor(self):
        for size in (1, 5, 20):
            with self.subTest(teachers=size):
                self.s["people"].clear()
                for n in range(1, size + 1):
                    self.add(n, "teacher")["talents"]["teach"] = 25
                    self.send(n, "work")
                for n in range(100, 120):
                    self.add(n, "baker", level=1, staff=False)
                    self.send(n, "work")
                row = self.close()["mastery"]
                self.assertEqual(sum(r.get("coins_from_mentor", 0) for r in row.values()), size)
                self.assertEqual([row[str(n)]["xp"] for n in range(1, size+1)], [5] * size)
                self.assertTrue(all(r.get("coins_from_mentor", 0) <= 1 for r in row.values()))

    def test_crown_released_on_departure_and_tie_between_two_challengers(self):
        for n, xp in enumerate((5, 6, 6), 1):
            self.add(n, "teacher")["xp"] = xp
        self.s["mastery_crown"] = "1"
        self.close()
        self.assertEqual(self.s["mastery_crown"], "")
        self.send(2, "work")
        self.close()
        self.assertEqual(self.s["mastery_crown"], "2")
        self.send(2, "ranking off")
        self.assertEqual(self.s["mastery_crown"], "3")
        self.close()
        self.send(2, "ranking on")
        self.close()
        self.assertEqual(self.s["mastery_crown"], "2")
        self.send(2, "leave")
        self.assertEqual(self.s["mastery_crown"], "3")
        self.assertNotIn("2", self.s["mastery"]["profiles"])

    def test_first_output_diploma_and_level_follow_acceptance_order(self):
        for ids in ((1, 2), (2, 1)):
            with self.subTest(ids=ids):
                self.s = city.new_city()
                self.s["people"].clear()
                for uid in ids:
                    p = self.add(uid, "", level=0, staff=False)
                    p["xp"] = 23
                self.send(2, "join baker")
                self.send(1, "join baker")
                self.close()
                for key in ("product:food", "diploma:baker", "level:2"):
                    self.assertEqual(self.s["mastery_firsts"][key]["uid"], "2")
                self.assertEqual(self.s["people"]["2"]["xp"], 41)
                self.send(2, "leave")
                self.assertEqual(self.s["mastery_firsts"]["product:food"]["uid"], "2")

    def test_expanded_slot_only_once_at_new_employment_record(self):
        self.add(1, "baker", coins=12)
        self.send(1, "open bakery")
        self.close()
        self.send(1, "expand")
        for n in (2, 3):
            self.send(n, "apply bakery")
        self.assertNotIn("expand_firm", self.close()["mastery"]["1"]["sources"])
        self.send(4, "apply bakery")
        row = self.close()["mastery"]["1"]["sources"]
        self.assertEqual(row["expand_firm"], 2)
        self.send(4, "join baker")
        self.close()
        self.send(4, "apply bakery")
        row = self.close()["mastery"]["1"]["sources"]
        self.assertNotIn("expand_firm", row)

    def test_partial_bonuses_do_not_advance_on_failure_or_retry(self):
        p = self.add(1, "baker")
        p["talents"] = dict(hands=1, coin=1, xp=1)
        self.isolate()
        for _ in range(10):
            self.send(1, "work")
            self.assertEqual(self.close()["production"]["baker"]["made"]["food"], 4)
        frozen = deepcopy(p["talent_meter"])
        self.s["stock"]["energy"] = 0
        self.send(1, "work")
        self.assertNotIn("mastery", self.close())
        self.assertEqual(frozen, p["talent_meter"])
        self.s["stock"]["energy"] = 12
        self.send(1, "work")
        saved = deepcopy(self.s)
        city.forecast(self.s)
        self.assertEqual(saved, self.s)
        self.assertEqual(self.close()["production"]["baker"]["made"]["food"], 5)
        self.assertLess(mastery.rate(dict(talents={"coin": 100000}), "coin"), mastery.UNIT // 2)

    def test_talent_and_idea_retry_preserve_one_transaction(self):
        p = self.add(1)
        p.update(xp=24, mastery_level=2, talent_points=1)
        c = post(1, "talent hands /idea new Расширить гавань", 1, 515)
        city.advance(self.s, [c, c], "sync", NOW)
        due = self.s["clock"]["next_boundary"]
        city.advance(self.s, [c], "tick", due)
        saved = deepcopy(self.s)
        city.advance(self.s, [c], "tick", due)
        self.assertEqual(self.s, saved)
        self.assertEqual((p["talents"], p["talent_points"], p["xp"]), ({"hands": 1}, 0, 24))
        self.assertEqual(self.s["future"]["next_id"], 2)


if __name__ == "__main__":
    unittest.main()
