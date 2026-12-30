"""Voluntary public intentions and both resource forecasts. No real posts or models."""
from copy import deepcopy
import json
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import city
import climate
import planning
import resident
from test_city import post
from test_facilities import NOW, WORKSHOP


class PlanningTest(unittest.TestCase):
    def setUp(self):
        self.s = city.new_city()
        self.s["people"].clear()
        self.s["stock"].update(food=60, wood=60, energy=60)
        self.serial = 0

    def add(self, uid, role="teacher", **kwargs):
        p = dict(city.person("Tester-" + str(uid), role, **kwargs), coins=12)
        self.s["people"][str(uid)] = p
        return p

    def send(self, uid, command, valid=True):
        self.serial += 1
        c = post(uid, command, self.s["turn"], self.serial)
        city.accept(self.s, [c])
        self.assertEqual(self.s["claimed"].get(str(uid)) == self.serial, valid, command)
        return c

    def close(self):
        city.resolve(self.s, NOW)
        return self.s["history"][-1]

    def forecast(self, horizon="next"):
        before = deepcopy(self.s)
        views = city.forecast(self.s)
        self.assertEqual(self.s, before)
        self.assertEqual(views, city.forecast(json.loads(json.dumps(before))))
        self.assertEqual(views["current"]["end"], views["next"]["start"])
        for row in views.values():
            for key, n in row["start"].items():
                used = row["used"].get(key, 0)
                self.assertLessEqual(used, row["demand"].get(key, 0))
                self.assertGreaterEqual(row["made"][key], 0)
                self.assertEqual(n + row["made"][key] - used, row["end"][key])
        return views[horizon]

    def test_one_comment_next_role_and_replay(self):
        first = self.send(1, "join builder /plan work")
        second = self.send(2, "join baker /plan work")
        before = deepcopy(self.s)
        city.accept(self.s, [first, second, post(1, "work /plan join miner", num=3)])
        self.assertEqual(before, self.s)
        self.assertEqual(self.s["planning"]["next"], {"1": "work", "2": "work"})
        view = self.forecast()
        self.assertEqual(view["entries"]["1"]["inputs"], {"wood": 3, "energy": 3})
        self.assertEqual(view["entries"]["2"]["inputs"], {"energy": 1})
        self.assertEqual(view["demand"], dict(wood=3, energy=5, food=2))
        self.assertEqual(view["made"]["food"], 4)
        self.assertIn("Общие планы", city.board(self.s))
        row = self.close()
        self.assertEqual(row["actions"], {"1": "join builder", "2": "join baker"})
        self.assertEqual(self.forecast("current"), view)
        self.assertEqual(self.s["claimed"], {})
        self.send(1, "work")
        self.send(2, "work")
        self.assertEqual(self.close()["plans"], {"1": "work", "2": "work"})
        self.assertEqual(self.s["stock"], view["end"])

    def test_missing_action_never_spends_pays_or_advances_lesson(self):
        self.add(1, "builder")
        self.add(2, "baker", level=0, staff=False)
        self.send(1, "work /plan work")
        self.send(2, "work /plan work")
        self.close()
        before = deepcopy(self.s)
        self.assertTrue(self.forecast("current")["entries"])
        row = self.close()
        self.assertEqual(row["moves"], {})
        self.assertEqual(row["actions"], {})
        self.assertEqual(self.s["stock"], before["stock"])
        for uid, p in self.s["people"].items():
            for key in ("coins", "level", "last", "skills"):
                self.assertEqual(p[key], before["people"][uid][key])
        self.assertEqual(self.forecast("current")["entries"], {})
        self.assertEqual(self.s["planning"], {"current": {}, "next": {}})

    def test_real_choice_supersedes_plan_without_changing_others(self):
        self.add(1, "miner")
        self.add(2, "smelter")
        self.send(1, "work /plan work")
        self.send(2, "work /plan work")
        # Newly mined ore is unavailable to the smelter until next shift.
        now, later = self.forecast("current"), self.forecast()
        self.assertEqual(now["risks"], ["ore"])
        self.assertEqual(now["entries"]["2"]["missing"], {"ore": 3})
        self.assertEqual(now["end"]["ore"], 3)
        self.assertEqual(now["used"]["energy"], 3)
        self.assertEqual(later["risks"], [])
        self.assertEqual(later["made"]["metal"], 3)
        self.close()
        self.send(1, "study teacher /plan work")
        view = self.forecast("current")
        self.assertEqual(view["entries"]["1"]["source"], "accepted")
        self.assertEqual(view["entries"]["2"]["source"], "plan")
        self.assertEqual(view["made"]["ore"], 0)
        self.assertEqual(self.forecast()["entries"]["1"]["role"], "teacher")
        self.send(2, "leave")
        self.assertNotIn("2", self.forecast("current")["entries"])
        self.close()
        self.assertEqual(self.s["planning"]["current"], {"1": "work"})

    def test_malformed_or_unauthorized_plans_never_take_a_deposit_or_a_move(self):
        p = self.add(1)
        self.add(2, local=True)
        for plan in ("join ghost", "build F1", "operate F1", "trade F1 food metal", "leave", "mayor resign",
                     "work /plan work", "work\n/city 2 leave", "work 80", "vote L-1 yes", "study <x>"):
            self.send(1, "open shop /plan " + plan, False)
        self.send(1, "leave /plan work", False)
        self.send(2, "work /plan work", False)
        self.send(3, "work /plan work", False)
        edited = post(1, "work /plan work", num=101)
        edited["updated_at"] = "changed"
        city.accept(self.s, [post(1, "work /plan work", num=100, kind="Bot"), edited,
                             post(1, "work /plan work", turn=2)])
        self.assertEqual((self.s["firms"], self.s["claimed"], self.s["planning"]["next"], p["coins"]),
                         ({}, {}, {}, 12))
        self.send(1, "open shop /plan join miner")
        self.assertTrue(self.forecast()["entries"]["1"]["unavailable"])

    def test_no_phantom_costs_when_households_or_builders_run_short(self):
        self.add(1, "builder")
        self.add(2, "teacher")
        self.s["stock"].update(food=1, energy=0, wood=2)
        self.send(1, "work")
        self.send(2, "work")
        view = self.forecast("current")
        self.assertEqual(view["risks"], ["energy", "food", "wood"])
        self.assertEqual(view["used"].get("wood", 0), 0)
        self.assertEqual(view["used"]["food"], 1)
        self.assertTrue(view["entries"]["1"]["blocked"])
        self.assertTrue(view["entries"]["1"]["hungry"])
        self.close()
        self.assertEqual(view["end"], self.s["stock"])

    def test_equipment_weather_and_practice(self):
        for role, staff in [("farmer", True), ("farmer", False), ("builder", True), ("builder", False)]:
            self.add(len(self.s["people"]) + 1, role, staff=staff)
        self.s.update(turn=5)
        self.s["stock"].update(tools=1, chips=1)
        for uid in range(1, 5):
            self.send(uid, "work")
        view = self.forecast("current")
        self.assertEqual(view["made"]["food"], 6)
        self.assertEqual(view["entries"]["3"]["inputs"], dict(wood=2, energy=2, tools=1, chips=1))
        self.assertEqual(view["entries"]["4"]["inputs"], dict(wood=1, energy=1))
        self.close()
        self.assertEqual(self.s["stock"], view["end"])

    def test_shared_kit_and_accepted_projects_after_vote(self):
        self.add(1)
        self.add(2)
        self.send(1, "propose teacher F1")
        self.send(2, "work")
        self.close()
        self.send(1, "work /plan build F1")
        self.assertTrue(self.forecast()["entries"]["1"]["unavailable"])
        self.send(2, "vote F1 yes /plan build f1")
        self.assertEqual(self.s["initiatives"]["F1"]["ballot"]["state"], "open")
        view = self.forecast()
        self.assertEqual(view["projects"]["F1"]["work"], 2)
        self.assertEqual(view["demand"]["wood"], 3)
        self.assertEqual(view["used"]["wood"], 3)
        self.close()
        self.s["stock"]["wood"] = 2
        blocked = self.forecast("current")
        self.assertEqual(blocked["demand"]["wood"], 3)
        self.assertEqual(blocked["risks"], ["wood"])
        self.assertTrue(all(x["blocked"] for x in blocked["entries"].values()))
        self.s["stock"]["wood"] = 60
        self.send(1, "build F1 /plan build F1")
        self.send(2, "build F1")
        self.close()
        self.assertEqual(self.s["stock"], view["end"])
        self.assertEqual(self.forecast("current")["demand"].get("wood", 0), 0)

    def facility(self, action, code):
        self.add(1, "builder")
        self.send(1, action)
        self.close()
        for _ in range(3):
            self.send(1, "build " + code)
            self.close()
        self.add(2)

    def test_port_contention_no_booking_and_real_reverse_order(self):
        self.facility("design F1 port", "F1")
        for plan in ("operate F1", "trade F1 energy food", "trade F1 food food"):
            self.send(1, "work /plan " + plan, False)
        self.send(2, "work /plan trade F1 food metal")
        self.send(1, "work /plan trade F1 food ore")
        view = self.forecast()
        self.assertEqual(view["made"]["metal"], 2)
        self.assertTrue(view["entries"]["1"]["unavailable"])
        self.assertNotIn("booking", self.s["initiatives"]["F1"])
        self.close()
        self.send(1, "trade F1 food ore")
        now = self.forecast("current")
        self.assertTrue(now["entries"]["2"]["unavailable"])
        self.assertEqual(now["made"]["ore"], 3)
        self.assertEqual(now["made"]["metal"], 0)
        self.close()
        self.assertEqual(now["end"], self.s["stock"])

    def test_mayor_floor_applies_only_on_copy(self):
        self.facility("design F1 port", "F1")
        self.s["governance"]["mayor"] = dict(uid="2", election="E-1", login="Tester-2",
            resource="food", initial=20, target=20, starts=5, ends=32, priority="", reserve=0)
        self.send(1, "work /plan trade F1 food metal")
        self.send(2, "mayor reserve 10")
        self.s["stock"]["food"] = 19
        view = self.forecast()
        self.assertEqual(self.s["governance"]["mayor"]["reserve"], 0)
        self.assertEqual(view["risks"], ["food"])
        self.assertEqual(view["entries"]["1"]["missing"], {"food": 1})
        self.assertTrue(view["entries"]["1"]["blocked"])
        self.assertEqual(view["end"]["food"], 16)
        self.assertEqual(view["made"]["metal"], 0)

    def test_custom_building_and_warehouse_accounting(self):
        self.facility(WORKSHOP, "F2")
        self.s["stock"]["metal"] = 1
        self.send(2, "work /plan operate F2")
        v = self.forecast()
        self.assertEqual(v["entries"]["2"]["inputs"], {"wood": 2, "metal": 1})
        self.assertEqual(v["made"]["tools"], 2)
        self.close()
        self.send(2, "operate F2")
        self.close()
        self.assertEqual(self.s["stock"], v["end"])

    def test_migration_active_firm_and_order_duplicate_sync_and_delayed_boundary(self):
        self.add(1, "baker")
        self.add(2)
        self.send(1, "open bakery")
        self.send(2, "request food 4 2")
        del self.s["planning"]
        before = deepcopy(self.s)
        city.migrate(self.s)
        city.migrate(self.s)
        self.assertEqual(self.s, dict(before, planning=dict(current={}, next={})))
        city.advance(self.s, [], "sync", NOW)
        after = deepcopy(self.s)
        view = self.forecast("current")
        city.advance(self.s, [], "sync", NOW)
        self.assertEqual(after, self.s)
        self.close()
        self.assertEqual(self.s["stock"], view["end"])
        comment = self.send(1, "supply 1 /plan work")
        self.forecast()
        self.assertEqual(self.s["market"]["orders"]["1"]["remaining"], 4)
        city.advance(self.s, [comment], "tick", "2026-01-03T00:19:00Z")
        after = deepcopy(self.s)
        city.advance(self.s, [comment], "tick", "2026-01-03T00:19:01Z")
        self.assertEqual(after, self.s)
        self.assertEqual(self.s["history"][-1]["moves"], {"1": comment["id"]})
        self.assertEqual(self.s["planning"]["current"], {"1": "work"})
        self.assertFalse(self.s["market"]["orders"])

    def test_agent_includes_one_plan_and_rechecks_snapshot(self):
        self.add(1, "builder")
        cfg = dict(id=1, chat=False, pr=False)
        gh = SimpleNamespace(uid="1", login="Tester-1", post=Mock(return_value="link"))
        self.s["planning"]["forecast"] = city.forecast(self.s)
        self.assertFalse(resident.allowed(self.s, gh, "work /plan leave"))
        self.assertFalse(resident.allowed(self.s, gh, "work", "work\n/city 1 leave"))
        self.assertFalse(resident.allowed(self.s, gh, "work", ["work"]))
        legacy = deepcopy(self.s)
        del legacy["planning"]
        self.assertFalse(resident.allowed(legacy, gh, "work", "work"))
        self.assertTrue(resident.allowed(legacy, gh, "work"))
        gh.snapshot = Mock(side_effect=[(self.s, []), (legacy, []), (self.s, []), (self.s, [])])
        with patch.object(resident, "GitHub", return_value=gh), \
                patch.object(resident, "think", return_value=dict(action="work", plan="join miner")) as think:
            self.assertIn("No post", resident.run(cfg, {}, Mock()))
            gh.post.assert_not_called()
            self.assertIn("submitted", resident.run(cfg, {}, Mock()))
            self.assertIn("forecast", think.call_args.args[1]["planning"])
        gh.post.assert_called_once_with("/city 1 work /plan join miner /rules " + resident.rulebook.CURRENT)
        msg = self.send(1, "work /plan join miner")
        self.assertEqual(resident.played(self.s, [msg], "1"), "accepted")

    def test_clear_plan_explains_why_frost_without_snow_is_unavailable(self):
        s = city.new_city()
        s["turn"] = 90
        s["climate"]["snow_depth"] = 0
        climate.configure(s)
        s["people"]["1"] = city.person("Planner", "builder", local=False, level=2, staff=True)
        s["planning"] = dict(current={}, next={"1": "clear"})
        self.assertTrue(planning.valid(s, "clear"))
        views = city.forecast(s)
        row = views["next"]["entries"]["1"]
        self.assertTrue(row["unavailable"])
        self.assertIn("нет снега", row["reason"])
        self.assertIn("снегопад", row["reason"])
        self.assertIn("нет снега", "\n".join(planning.board(s, views)))
        self.assertEqual(views["next"]["turn"], 91)
        self.assertEqual(climate.season(91), "winter")
        self.assertEqual(views["next"]["climate"]["snowfall"], 0)

        last = city.new_city()
        last["turn"] = 120
        last["climate"]["snow_depth"] = 0
        climate.configure(last)
        self.assertFalse(planning.valid(last, "clear"))


if __name__ == "__main__":
    unittest.main()
