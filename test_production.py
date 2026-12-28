"""Supply chains, saved shifts and the JSON interface used by autonomous residents."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import city
from economy import CATALOG
from production import BASIC, install, read_catalog
import resident
from resident_proposals import proposal_file
from test_city import post

NOW = "2026-01-01T10:00:00Z"
OPTICS = dict(name="Оптик", site="engineer", inputs={"quartz": 2, "energy": 1},
              outputs={"glass": 3}, resources={"glass": "Стекло"})


class CatalogTest(unittest.TestCase):
    def setUp(self):
        # A future PR may add the very profession used in the documentation.
        original = {"baker", "miner", "smelter", "refiner", "chipmaker", "toolsmith", "stoker"}
        recipes = {k: v for k, v in read_catalog(CATALOG).items() if k in original}
        with patch("economy.read_catalog", return_value=recipes):
            self.s = city.new_city()

    def test_existing_shift_claims_firm_and_receipts_survive_sync(self):
        s = self.s
        city.accept(s, [post(1, "create brewer Пивовар energy food")])
        city.resolve(s, NOW)
        s["people"]["1"]["coins"] = 6
        city.accept(s, [post(1, "open shop C4", 2), post(2, "join baker", 2)])
        # Reconstruct a pre-catalog snapshot with its original three resources.
        del s["resources"], s["construction"], s["initiatives"]
        for role in set(s["recipes"]) - {"baker", "brewer"}:
            for field in ("jobs", "recipes", "limits"):
                del s[field][role]
        s["stock"] = {k: s["stock"][k] for k in BASIC}
        h = s["history"][-1]
        del h["production"], h["equipment"]
        h["change"] = {k: h["change"][k] for k in BASIC}
        before = deepcopy(s)
        city.migrate(s)
        for k, v in before.items():
            if k in ("jobs", "recipes", "stock", "limits"):
                self.assertEqual(v, {code: s[k][code] for code in v})
            else:
                self.assertEqual(v, s[k], k)
        self.assertIn("Микрочипы", city.board(s))
        self.assertEqual(s["stock"]["chips"], 0)
        s["stock"]["chips"] = 7
        once = json.dumps(s)
        city.migrate(s)
        self.assertEqual(once, json.dumps(s))

    def test_later_file_supplies_earlier_recipe_and_persists(self):
        lens = dict(name="Линзовщик", site="teacher", inputs={"glass": 2},
                    outputs={"lens": 1}, resources={"lens": "Линза"})
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "lensmaker.json").write_text(json.dumps(lens))
            (folder / "optician.json").write_text(json.dumps(OPTICS))
            city.migrate(self.s, folder)
        self.s["stock"].update(quartz=2)
        with tempfile.TemporaryDirectory() as empty:
            city.migrate(self.s, Path(empty))
        city.accept(self.s, [post(1, "join lensmaker"), post(2, "join optician")])
        city.resolve(self.s, NOW)
        self.assertEqual(self.s["stock"]["glass"], 3)
        self.assertEqual(self.s["stock"]["lens"], 0)
        city.accept(self.s, [post(1, "work", 2)])
        city.resolve(self.s, NOW)
        self.assertEqual(self.s["stock"]["glass"], 1)
        self.assertEqual(self.s["stock"]["lens"], 1)
        self.assertIn("Линза", city.board(self.s))

    def test_invalid_or_ambiguous_production_rolls_back_whole_catalog(self):
        before = deepcopy(self.s)
        rec = dict(name="Стеклодув", site="engineer", inputs={"glass": 1},
                   outputs={"vase": 2}, resources={"vase": "Ваза"})
        for fields in (dict(inputs={}), dict(inputs={"ghost": 1}), dict(inputs={"vase": 1}),
                       dict(inputs={"glass": 9}), dict(inputs={"glass": True}),
                       dict(outputs={"vase": 0}), dict(outputs={"vase": 1.5}),
                       dict(outputs={"vase": 3, "food": 3}), dict(outputs={"vase": 3}, resources={}),
                       dict(resources={"vase": "<img>"}), dict(resources={"vase": "ЕДА"}),
                       dict(outputs={"glass": 2}, inputs={"wood": 1}, resources={"glass": "Стекло"}),
                       dict(outputs={"wood": 1}, resources={"wood": "Лес"}),
                       dict(site="mine"), dict(name="Пекарь"), dict(run="evil")):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                install(self.s, {"optician": OPTICS, "blower": dict(rec, **fields)})
            self.assertEqual(before, self.s)
        with self.assertRaises(ValueError):
            install(self.s, {"optician": dict(OPTICS, inputs={"vase": 1}), "blower": rec})
        with self.assertRaises(ValueError):
            install(self.s, {"miner": dict(self.s["recipes"]["miner"], inputs={"energy": 1})})
        self.assertEqual(before, self.s)

    def test_json_duplicate_keys_rejected_before_registration(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            data = json.dumps(OPTICS).replace('"glass": 3', '"glass": 1, "glass": 3')
            (folder / "optician.json").write_text(data)
            with self.assertRaises(ValueError):
                city.migrate(self.s, folder)
        self.assertNotIn("glass", self.s["stock"])

    def test_resident_receives_catalog_and_can_propose_one_product(self):
        s = self.s
        city.accept(s, [post(1, "join chipmaker")])
        city.resolve(s, NOW)
        before = deepcopy(s)
        info = resident.context(s, [], {"id": 1, "chat": False, "pr": True}, {})
        self.assertEqual(info["resources"]["quartz"], "Кварц")
        report = info["history"][-1]["production"]["chipmaker"]
        self.assertEqual(report["missing"], {"silicon": 2, "metal": 1})
        spec = dict(OPTICS, kind="profession", code="optician", why="Избыток кварца")
        path, text, summary = proposal_file(s, spec)
        self.assertEqual(path, "professions/optician.json")
        self.assertEqual(json.loads(text), OPTICS)
        self.assertIn("стекло +3", summary)
        for fields in (dict(outputs={"food": 3}, inputs={"wood": 1}, resources={}),
                       dict(inputs={"other": 1}), dict(site=[]), dict(outputs=[]),
                       dict(resources={"glass": "Руда"}), dict(script="run")):
            self.assertIsNone(proposal_file(s, dict(spec, **fields)))
        self.assertEqual(before, s)


class ProductionTest(unittest.TestCase):
    def setUp(self):
        self.s = city.new_city()

    def shift(self, *commands):
        s = self.s
        city.accept(s, [post(i, cmd, s["turn"]) for i, cmd in enumerate(commands, 1)])
        self.assertEqual(len(s["claimed"]), len(commands))
        city.resolve(s, NOW)
        self.assertGreaterEqual(min(s["stock"].values()), 0)
        return s["history"][-1]

    def test_three_stages_in_both_worker_orders(self):
        roles = ["miner", "smelter", "refiner", "chipmaker", "toolsmith"]
        for order in [roles, roles[::-1]]:
            self.s = city.new_city()
            stock = self.s["stock"]
            for shift, expected in enumerate([(3, 2, 0, 0, 0, 0), (3, 2, 3, 2, 0, 0),
                                              (3, 2, 3, 2, 2, 2), (3, 2, 3, 2, 3, 3)]):
                h = self.shift(*["work" if shift else "join " + r for r in order])
                keys = ("ore", "quartz", "metal", "silicon", "tools", "chips")
                self.assertEqual(tuple(stock[k] for k in keys), expected)
                self.assertEqual(h["equipment"], {"tools": 1, "chips": 1} if shift == 3 else {})
            self.assertEqual(h["production"]["miner"]["made"], {"ore": 3, "quartz": 2})
            self.assertEqual(h["production"]["chipmaker"]["used"], {"silicon": 2, "metal": 1, "energy": 1})
            self.assertIn("На стройку", city.board(self.s))

    def test_competing_batches_do_not_double_spend_or_pay_on_shortage(self):
        self.s["stock"].update(metal=2, silicon=2)
        h = self.shift("join toolsmith", "join chipmaker")
        self.assertEqual(h["production"]["chipmaker"], dict(blocked=1, completed=0, used={}, made={},
                                                          missing={"metal": 1}))
        self.assertEqual(self.s["stock"]["silicon"], 2)
        self.assertEqual(self.s["stock"]["metal"], 0)
        self.assertEqual(self.s["people"]["2"]["coins"], 0)
        self.assertEqual(self.s["people"]["1"]["coins"], 3)
        self.assertIn("не хватило металл 1", city.board(self.s))
        # A failed batch must not claim any of the later worker's ingredients.
        self.s = city.new_city()
        self.s["stock"].update(metal=2, silicon=1)
        h = self.shift("join chipmaker", "join toolsmith")
        self.assertEqual(h["production"]["toolsmith"]["completed"], 1)
        self.assertEqual(self.s["stock"]["silicon"], 1)

    def test_equipment_only_used_on_success_and_only_once(self):
        for food, wood, energy, staff, points in [(0, 3, 4, True, 0), (1, 1, 4, True, 0),
                                                  (1, 3, 2, True, 0), (1, 2, 3, True, 3),
                                                  (1, 2, 3, False, 1)]:
            s = city.new_city()
            s["people"] = {"1": city.person("Строитель", "builder", local=True, staff=staff)}
            s["stock"].update(food=food, wood=wood, energy=energy, tools=1, chips=1)
            city.resolve(s, NOW)
            self.assertEqual(s["progress"], points)
            use = int(points == 3)
            self.assertEqual(s["stock"]["wood"], wood - points + use)
            self.assertEqual(s["stock"]["energy"], energy - 1 - points + use)
            self.assertEqual(s["stock"]["tools"], 1 - use)
            self.assertEqual(s["stock"]["chips"], 1 - use)
            self.assertEqual(s["people"]["1"]["coins"], points)

    def test_equipment_reserved_for_a_workshop_is_not_reused_by_builders(self):
        self.s["stock"].update(tools=1, chips=1)
        h = self.shift("create cook Повар tools food", "join builder")
        self.assertEqual(h["equipment"], {"chips": 1})
        self.assertEqual(h["change"]["wood"], 0)
        self.assertEqual(self.s["stock"]["tools"], 0)
        self.assertEqual(self.s["stock"]["chips"], 0)

    def test_study_and_helper_use_full_inputs_and_reduced_output(self):
        self.shift("study miner")
        self.shift("work")
        p = self.s["people"]["1"]
        self.assertEqual(p["skills"], ["miner"])
        self.assertFalse(p["staff"])
        self.assertEqual(p["coins"], 2)
        stats = self.shift("work")["production"]["miner"]
        self.assertEqual(stats["made"], {"ore": 1, "quartz": 1})
        self.assertEqual(stats["used"], {"energy": 2})
        self.assertEqual(p["coins"], 3)

    def test_firm_only_gets_paid_for_complete_batches(self):
        s = self.s
        owner = s["people"]["1"] = city.person("Tester-1", "chipmaker")
        owner["coins"] = 6
        s["stock"].update(silicon=4, metal=0)
        h = self.shift("open lab C4", "apply lab")
        firm = s["firms"]["lab"]
        self.assertEqual(h["production"]["chipmaker"]["blocked"], 2)
        self.assertEqual((s["stock"]["silicon"], firm["revenue"], owner["coins"]), (4, 0, 0))
        s["stock"]["metal"] = 1
        stats = self.shift("work", "work")["production"]["chipmaker"]
        self.assertEqual((stats["completed"], stats["blocked"]), (1, 1))
        self.assertEqual((firm["revenue"], firm["dividends"]), (5, 1))
        self.assertEqual((owner["coins"], s["people"]["2"]["coins"]), (5, 0))
        self.assertEqual((s["stock"]["silicon"], s["stock"]["chips"]), (2, 2))

    def test_simple_create_cannot_shortcut_high_value_outputs(self):
        s = self.s
        s["stock"]["ore"] = 1
        city.accept(s, [post(1, "create forge Печь unknown food", num=1),
                        post(1, "create forge Печь food chips", num=2),
                        post(1, "create forge Печь ore energy", num=3),
                        post(1, "work", num=4)])
        self.assertEqual(s["claimed"], {"1": 3})
        self.assertEqual(s["stock"]["ore"], 1)
        city.resolve(s, NOW)
        self.assertEqual(s["stock"]["ore"], 0)
        self.assertEqual(s["history"][-1]["production"]["forge"]["made"], {"energy": 3})
        self.assertEqual(s["people"]["1"]["coins"], 3)
