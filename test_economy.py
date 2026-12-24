import copy
import json
from pathlib import Path
import tempfile
import unittest

from city import JOBS, accept, board, new_city, resolve
from economy import hiring, migrate, seats
from test_city import post


class EconomyTest(unittest.TestCase):
    def setUp(self):
        self.s = new_city()
        self.n = 0

    def send(self, uid, command, accepted=True):
        self.n += 1
        accept(self.s, [post(uid, command, self.s["turn"], num=self.n)])
        self.assertEqual(self.s["claimed"].get(str(uid)) == self.n, accepted, command)

    def close(self):
        resolve(self.s, "2026-01-01T10:00:00Z")

    def test_existing_city_and_catalog(self):
        self.send(1, "join builder")
        live = self.s
        for key in ("recipes", "creators", "firms"):
            del live[key]
        live["jobs"] = JOBS.copy()
        for resident in live["people"].values():
            for key in ("skills", "auto", "firm"):
                del resident[key]
        old = copy.deepcopy(live)
        migrate(live)
        for key in ["turn", "progress", "history", "claimed", "stock"]:
            self.assertEqual(live[key], old[key])
        self.assertEqual(set(live["people"]), set(old["people"]))
        migrated = copy.deepcopy(live)
        migrate(live)
        self.assertEqual(live, migrated)
        self.assertIn("baker", board(live))

    def test_new_recipe_operates_and_persists(self):
        self.send(1, "create brewer Пивовар energy food")
        self.send(2, "create brewer Винодел wood food", False)
        self.send(2, "join brewer")
        self.close()
        self.assertEqual(self.s["people"]["1"]["detail"], "энергия −1, еда +3")
        self.assertEqual(self.s["people"]["2"]["level"], 1)
        self.send(1, "create writer Писатель energy wood", False)
        self.send(1, "leave")
        self.close()
        self.send(1, "create writer Писатель energy wood", False)
        self.assertEqual(seats(self.s, "brewer"), 1)

    def test_reject_unsafe_and_conflicting_jobs(self):
        for cmd in ["create square Мэр energy food", "create constructor Мэр energy food",
                    "create smith Пекарь energy food", "create baker Мэр energy food",
                    "create test Тест wood wood", "create nurse <img> wood food",
                    "create test Тест food gold", "join missing", "apply ghost",
                    "open boss", "expand", "close", "auto hack"]:
            self.send(1, cmd, False)
        self.assertNotIn("1", self.s["people"])

    def test_catalog_bounds(self):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            spec = dict(name="Мельник", input="wood", output="food", amount=999, site="farmer")
            (folder/"miller.json").write_text(json.dumps(spec))
            with self.assertRaises(ValueError):
                migrate(self.s, folder)

    def test_training_retains_wealth_and_skills(self):
        self.send(1,"join farmer")
        self.close()
        self.send(1,"study baker")
        self.close()
        self.send(1,"work")
        self.close()
        p = self.s["people"]["1"]
        self.assertEqual(p["skills"], ["farmer", "baker"])
        self.assertEqual(p["coins"], 5)
        self.send(1, "join farmer")
        self.assertTrue(p["staff"])

    def startup(self):
        self.send(1, "join farmer")
        self.close()
        self.send(1, "open green", False)
        self.send(1, "work")
        self.close()
        self.send(1, "open green")
        self.assertEqual(self.s["people"]["1"]["coins"], 0)
        self.assertEqual(hiring(self.s, "green"), 2)
        self.assertEqual(seats(self.s, "farmer"), 1)

    def test_private_market(self):
        self.startup()
        self.send(2, "apply green")
        self.send(3, "apply green")
        self.send(4, "apply green", False)
        self.close()
        self.assertEqual(self.s["firms"]["green"]["revenue"], 15)
        self.assertEqual(self.s["people"]["2"]["coins"], 4)
        self.assertEqual(self.s["people"]["1"]["coins"], 7)
        self.send(2, "close", False)
        self.send(2, "expand", False)
        self.send(1, "expand")
        self.assertEqual(hiring(self.s, "green"), 1)
        self.send(4, "apply green")
        self.close()
        self.send(1, "close")
        self.assertFalse(self.s["firms"])
        self.assertTrue(all(not p["firm"] for p in self.s["people"].values()))
        self.assertEqual(self.s["people"]["2"]["skills"], ["farmer"])
        self.assertEqual(self.s["people"]["2"]["coins"], 4)

    def test_founder_absence(self):
        self.startup()
        self.send(2, "apply green")
        self.close()
        for _ in range(8):
            self.send(2, "work")
            self.close()
        self.assertNotIn("1", self.s["people"])
        self.assertFalse(self.s["firms"])
        self.assertFalse(self.s["people"]["2"]["staff"])

    def test_no_recipe_salary_without_inputs(self):
        self.s["stock"]["energy"] = 0
        self.s["people"]["n3"]["local"] = False
        self.send(1, "join baker")
        self.close()
        self.assertEqual(self.s["people"]["1"]["coins"], 0)

    def test_auto_and_override(self):
        self.send(1, "auto founder")
        for _ in range(3):
            self.close()
        self.assertIn("shop-1", self.s["firms"])
        self.send(2, "auto income")
        self.assertEqual(self.s["people"]["2"]["firm"], "shop-1")
        self.send(1, "work")
        self.close()
        self.assertFalse(self.s["people"]["1"]["auto"])
        self.assertEqual(self.s["people"]["2"]["auto"], "income")

    def test_auto_city_chooses_scarce_resource(self):
        for res, role in [("food","farmer"), ("energy","engineer"), ("wood","forester")]:
            self.s = new_city()
            self.s["stock"][res] = 0
            self.send(1, "auto city")
            self.assertEqual(self.s["people"]["1"]["role"], role)

    def test_infrastructure_increases_capacity(self):
        self.s["progress"] = 23
        self.close()
        self.assertEqual(seats(self.s,"fisher"), 2)
