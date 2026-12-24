"""Use only synthetic snapshots and Issue comments."""
from copy import deepcopy
import json
import unittest
from unittest.mock import patch

import city
import land
import resident
from test_city import post


class LandTest(unittest.TestCase):
    def setUp(self):
        self.s = city.new_city()

    def founder(self, uid):
        p = city.person(f"Tester-{uid}", "farmer")
        p["coins"] = 10
        self.s["people"][str(uid)] = p
        return p

    def test_existing_city_keeps_progress_and_pending_moves(self):
        city.accept(self.s, [post(11, "join builder")])
        self.s.update(built=14, progress=19)
        city.capacity(self.s)
        del self.s["land"]
        before = deepcopy(self.s)
        city.migrate(self.s)
        self.assertEqual(self.s, dict(before, land=self.s["land"]))
        m = self.s["land"]
        self.assertEqual(m["current"], "library")
        self.assertEqual(m["buildings"]["market"]["level"], 3)
        self.assertEqual(m["buildings"]["library"]["level"], 2)
        saved = json.dumps(self.s)
        city.migrate(self.s)
        self.assertEqual(saved, json.dumps(self.s))

    def test_completion_and_upgrades_do_not_require_more_land(self):
        plots = deepcopy(self.s["land"]["plots"])
        for n in range(13):
            m = self.s["land"]
            key = m["current"]
            b = m["buildings"][key]
            self.assertEqual(b["name"], city.PROJECTS[n % 6])
            self.assertEqual(b["level"], n // 6)
            old_limit = self.s["limits"][b["service"]]
            self.s["progress"] = 23
            city.resolve(self.s, "2026-01-01T10:00:00Z")
            new = self.s["land"]["buildings"][key]
            self.assertEqual(new, dict(b, level=b["level"] + 1))
            self.assertEqual(self.s["news"][0]["plot"], b["plot"])
            self.assertEqual(self.s["limits"][b["service"]], old_limit + 1)
            self.assertEqual(self.s["land"]["plots"], plots)
            self.assertGreater(self.s["progress"], 0)

    def test_blocked_construction_does_not_change_map(self):
        self.s["progress"] = 23
        self.s["stock"]["food"] = 0
        city.accept(self.s, [post(i, "study teacher") for i in range(1, 10)])
        before = deepcopy(self.s["land"])
        city.resolve(self.s, "2026-01-01T10:00:00Z")
        self.assertEqual(self.s["land"], before)
        self.assertEqual(self.s["progress"], 23)

    def test_race_for_one_plot_and_second_choice(self):
        a, b = self.founder(1), self.founder(2)
        city.accept(self.s, [post(2, "open shopb C4", num=11),
                             post(1, "open shopa c4", num=10)])
        self.assertEqual(a["coins"], 4)
        self.assertEqual(b["coins"], 10)
        self.assertEqual(self.s["claimed"], {"1": 10})
        self.assertNotIn("C4", land.free_plots(self.s))
        self.assertNotIn("shopb", self.s["firms"])
        city.accept(self.s, [post(2, "open shopb", num=12)])
        self.assertEqual(self.s["firms"]["shopb"]["plot"], "A3")
        self.assertIn("C4", city.board(self.s))
        city.resolve(self.s, "2026-01-01T10:00:00Z")
        city.accept(self.s, [post(1, "expand", 2), post(2, "leave", 2)])
        site = self.s["land"]["buildings"]["firm-shopa"]
        self.assertEqual((site["plot"], site["level"]), ("C4", 2))
        self.assertIn("A3", land.free_plots(self.s))

    def test_invalid_plot_cannot_debit_or_claim(self):
        p = self.founder(1)
        for i, code in enumerate(["B1", "C1", "D5", "B3", "Z99", "A3 C5", "<img>"], 1):
            city.accept(self.s, [post(1, "open shop " + code, num=i)])
        self.assertEqual(p["coins"], 10)
        self.assertFalse(self.s["firms"])
        self.assertFalse(self.s["claimed"])

    def test_no_land_left_preserves_business_and_waiting_order(self):
        for i in range(1, 9):
            self.founder(i)
            city.accept(self.s, [post(i, f"open firm{i}")])
        self.assertFalse(land.free_plots(self.s))
        firms = self.s["firms"]
        self.assertEqual(len(firms), 8)
        self.assertNotIn("plot", firms["firm7"])
        self.assertNotIn("plot", firms["firm8"])
        assigned = {k: f["plot"] for k, f in firms.items() if "plot" in f}
        city.resolve(self.s, "2026-01-01T10:00:00Z")
        self.assertEqual(firms["firm7"]["revenue"], 5)
        city.accept(self.s, [post(2, "close", 2)])
        self.assertEqual(firms["firm7"]["plot"], assigned.pop("firm2"))
        self.assertNotIn("plot", firms["firm8"])
        city.migrate(self.s)
        self.assertNotIn("firm-firm2", self.s["land"]["buildings"])
        for key, code in assigned.items():
            self.assertEqual(firms[key]["plot"], code)

    def test_firm_migration_and_resident_context(self):
        p = self.founder(1)
        city.accept(self.s, [post(1, "open tools"), post(2, "apply tools")])
        del self.s["land"]
        del self.s["firms"]["tools"]["plot"]
        before = deepcopy(self.s)
        city.migrate(self.s)
        self.assertEqual(p["firm"], "tools")
        self.assertEqual(self.s["people"], before["people"])
        code = self.s["firms"]["tools"]["plot"]
        self.assertEqual(self.s["firms"]["tools"], dict(before["firms"]["tools"], plot=code))
        self.assertEqual(self.s["land"]["buildings"]["firm-tools"]["plot"], code)
        context = resident.context(self.s, [], dict(id=1, chat=False, pr=False), {})
        self.assertNotIn(code, context["free_plots"])
        self.assertIn("C4", context["free_plots"])

    def test_catalog_extension_and_protected_address(self):
        plan = deepcopy(land.CATALOG)
        plan["plots"]["C5"]["zone"] = "public"
        plan["buildings"]["lab"] = dict(plot="C5", name="Лаборатория", template="office")
        land.validate(plan)
        with patch.object(land, "CATALOG", plan):
            trial = deepcopy(self.s)
            city.migrate(trial)
            self.assertEqual(trial["land"]["buildings"]["lab"]["plot"], "C5")
            self.assertNotIn("C5", land.free_plots(trial))

        self.founder(1)
        city.accept(self.s, [post(1, "open shop C5")])
        with patch.object(land, "CATALOG", plan), self.assertRaises(ValueError):
            city.migrate(self.s)
        self.assertEqual(self.s["firms"]["shop"]["plot"], "C5")

    def test_check_boundaries_and_occupancy(self):
        for change in (dict(x=0), dict(y=590), dict(width=-1), dict(width=True),
                       dict(x=369, y=223), dict(zone="unknown")):
            plan = deepcopy(land.CATALOG)
            plan["plots"]["A3"].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                land.validate(plan)
        for change in (dict(plot="A2"), dict(plot="A3"), dict(plot="Z9"),
                       dict(name="<script>"), dict(id="square")):
            plan = deepcopy(land.CATALOG)
            plan["projects"][0].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                land.validate(plan)
