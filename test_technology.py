"""Effects are public stock, never personal output. Use isolated synthetic shifts."""
from copy import deepcopy
import json
import unittest

import city
import resident
import technology
from test_city import post
from test_facilities import NOW


class TechnologyTest(unittest.TestCase):
    def setUp(self):
        self.s = city.new_city()
        self.s["people"].clear()
        self.s["stock"].update(food=60, wood=60, energy=60)
        self.sc = self.s["science"]

    def register(self, *fields):
        for key in fields:
            code = f'S-{self.sc["next_id"]}'
            self.sc["next_id"] += 1
            self.sc["discoveries"][code] = dict(field=key, name=f"Идея {code}", completed=1)
        return technology.refresh(self.sc)

    def add(self, uid, role, **args):
        p = dict(city.person(f"Tester-{uid}", role, **args), coins=30)
        self.s["people"][str(uid)] = p
        return p

    def send(self, uid, command="work"):
        turn = self.s["turn"]
        city.accept(self.s, [post(uid, command, turn, turn * 100 + uid)])
        self.assertIn(str(uid), self.s["claimed"], command)

    def close(self):
        city.resolve(self.s, NOW)
        return self.s["history"][-1]

    def test_graph_complete_ordered_and_resources_unique(self):
        tree = self.sc["tree"]
        self.assertEqual(tree.keys(), self.sc["fields"].keys())
        self.assertEqual(len({n["resource"] for n in tree.values()}), len(tree))
        seen = set()
        for key, node in tree.items():
            self.assertIn(node["resource"], self.s["resources"])
            self.assertLessEqual(set(node["requires"]), seen)
            self.assertGreaterEqual(node["threshold"], 2 * node["max_level"])
            seen.add(key)

    def test_advanced_discoveries_wait_and_unlock_together_at_each_level(self):
        self.assertEqual(self.register("electronics", "electronics", "automation", "logistics"), {})
        self.assertEqual(self.sc["tree"]["electronics"]["missing"], ["automation", "logistics"])
        self.assertEqual(self.register("ecology", "energy"), {"ecology": 1, "energy": 1})
        self.assertEqual(self.register("materials"), dict(materials=1, automation=1, logistics=1, electronics=1))
        self.register("energy", "ecology", "automation", "logistics")
        self.assertEqual(self.sc["tree"]["automation"]["missing"], ["materials"])
        self.assertEqual(self.sc["tree"]["electronics"]["level"], 1)
        self.assertEqual(self.register("materials"), dict(materials=2, automation=2, logistics=2, electronics=2))
        self.assertEqual(self.register("materials", "electronics"), {})
        self.assertEqual(self.sc["tree"]["electronics"]["discoveries"], 3)
        self.assertEqual(self.sc["tree"]["electronics"]["level"], 2)

    def test_migration_of_older_register_and_pending_order(self):
        self.add(1, "engineer")
        self.send(1)
        self.register("energy", "electronics")
        del self.sc["tree"]
        old = deepcopy(self.s)
        city.migrate(self.s)
        self.assertEqual(self.sc["tree"]["energy"]["level"], 1)
        self.assertEqual(self.sc["tree"]["electronics"]["level"], 0)
        restored = deepcopy(self.s)
        del restored["science"]["tree"]
        self.assertEqual(restored, old)
        self.assertEqual(self.close()["moves"], old["claimed"])
        self.assertEqual(self.sc["tree"]["energy"]["progress"], 1)
        saved = json.loads(json.dumps(self.s))
        city.migrate(self.s)
        self.assertEqual(self.s, saved)
        self.assertEqual(resident.science_context(self.s, "1")["tree"], self.sc["tree"])
        self.assertIn("Дерево технологий", city.board(self.s))

    def test_first_discovery_is_effective_next_turn_only(self):
        self.add(1, "scientist")
        self.add(2, "engineer")
        self.send(1, "invent energy Генератор")
        self.send(2)
        self.close()
        self.send(2, "vote S-1 yes")
        self.close()
        self.send(2, "pledge S-1 5")
        self.close()
        for i in range(6):
            self.send(1, "research S-1")
            self.send(2)
            receipt = self.close()
            if i < 5:
                self.assertNotIn("technology", receipt)
        self.assertEqual(receipt["technology"], dict(unlocked={"energy": 1}, production={}))
        self.assertEqual(self.sc["tree"]["energy"]["progress"], 0)
        self.send(2)
        self.assertEqual(self.close()["technology"]["production"]["energy"]["progress"], 1)

    def test_one_meter_for_many_workers_idle_shift_and_carry_on_upgrade(self):
        self.register("ecology")
        self.add(1, "farmer")
        self.add(2, "fisher")
        self.add(3, "baker")
        for _ in range(3):
            for uid in (1, 2, 3):
                self.send(uid)
            self.assertEqual(self.close()["change"]["food"], 7 + 5 + 4 - 3)
        self.assertNotIn("technology", self.close())
        self.register("ecology", "ecology")
        self.send(3)
        row = self.close()
        self.assertEqual(row["change"]["food"], 4 + 1 - 1)
        self.assertEqual(row["technology"]["production"]["ecology"],
                         dict(level=2, progress=1, bonus=1, resource="food"))
        self.assertIn("Еда +1", city.board(self.s))

    def test_no_production_on_missing_inputs_or_lessons(self):
        self.register(*technology.BRANCHES)
        self.add(1, "chipmaker")
        self.add(2, "engineer", level=1)
        self.send(1)
        self.send(2)
        row = self.close()
        self.assertEqual(row["production"]["chipmaker"]["blocked"], 1)
        self.assertNotIn("technology", row)
        self.assertTrue(all(n["progress"] == 0 for n in self.sc["tree"].values()))

    def test_workshops_count_once_imports_and_failed_operations_do_not(self):
        self.register(*technology.BRANCHES)
        services = dict(F1=dict(kind="trade", made={"ore": 3}), F2=dict(kind="make", made={}),
                        F3=dict(kind="make", made={"tools": 2, "chips": 1}))
        effects = technology.produce(self.s, set(), {"smith": dict(made={"tools": 2})}, services)
        self.assertEqual(set(effects), {"automation", "electronics"})
        self.assertEqual(effects["automation"]["progress"], 1)
        self.assertEqual(self.sc["tree"]["logistics"]["progress"], 0)

    def test_no_extra_market_payment_or_firm_income(self):
        self.add(1, "teacher")
        self.add(2, "forester")
        self.send(1, "request wood 8 2")
        self.send(2, "open green")
        self.close()
        self.send(2, "supply 1")
        control = deepcopy(self.s)
        city.resolve(control, NOW)
        self.register("materials")
        self.sc["tree"]["materials"]["progress"] = 3
        row = self.close()
        self.assertEqual(row["change"]["wood"], 7)
        self.assertEqual(row["market"][0]["amount"], 6)
        for key in ("market", "firms", "treasury", "people"):
            self.assertEqual(self.s[key], control[key], key)

    def test_bonus_arrives_after_consumption_and_forecast_is_read_only(self):
        self.register("energy")
        self.sc["tree"]["energy"]["progress"] = 3
        self.s["stock"]["energy"] = 0
        self.add(1, "engineer")
        for uid in range(2, 7):
            self.add(uid, "miner")
        for uid in range(1, 7):
            self.send(uid)
        frozen = deepcopy(self.s)
        forecast = city.forecast(self.s)
        self.assertEqual(self.s, frozen)
        self.assertEqual(forecast["current"]["technology"], {"energy": 1})
        self.assertEqual(forecast["current"]["made"]["energy"], 9)
        self.assertEqual(forecast["next"]["start"]["energy"], 1)
        self.assertIn("В выпуске учтены технологии", city.board(self.s))
        row = self.close()
        self.assertEqual(row["production"]["miner"]["completed"], 4)
        self.assertEqual(row["production"]["miner"]["blocked"], 1)
        self.assertEqual(self.s["stock"], forecast["current"]["end"])
        self.assertEqual(row["change"]["energy"], 1)
