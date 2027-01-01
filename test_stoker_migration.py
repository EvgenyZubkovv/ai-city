"""Built-in profession migration must never overwrite a resident's own craft."""
from copy import deepcopy
import unittest

import city
import construction
import economy
import land
import production
import workplaces
from test_city import post

NOW = "2026-01-01T10:00:00Z"


class StokerMigrationTests(unittest.TestCase):
    def master_like(self):
        """A city made before the climate catalogue contains a stoker."""
        s = city.new_city()
        for field in ("jobs", "recipes", "limits"):
            s[field].pop("stoker", None)
        s.pop("builtins", None)
        city.capacity(s)
        city.construction.configure(s)
        land.refresh(s)
        s["people"]["1"] = city.person("Tester", "", local=False, level=2, staff=False)
        return s

    def create_and_open(self, command, name):
        s = self.master_like()
        self.assertTrue(city.process(s, "1", "Tester", command))
        s["people"]["1"].update(coins=20, skills=[s["people"]["1"]["role"]])
        self.assertTrue(city.process(s, "1", "Tester", "open " + name))
        return s

    def test_code_conflict_keeps_the_old_craft_and_creates_a_free_stoker(self):
        s = self.create_and_open("create stoker Альфа wood energy", "stoker")
        recipe = deepcopy(s["recipes"]["stoker"])
        firm = deepcopy(s["firms"]["stoker"])
        self.assertEqual(s["creators"]["stoker"], "1")
        city.migrate(s)
        code = s["builtins"]["stoker"]
        self.assertNotEqual(code, "stoker")
        self.assertEqual(s["jobs"]["stoker"], "Альфа")
        self.assertEqual(s["recipes"]["stoker"], recipe)
        self.assertEqual(s["firms"]["stoker"], firm)
        self.assertEqual(s["creators"]["stoker"], "1")
        self.assertIn("stoker", s["people"]["1"]["skills"])
        self.assertEqual(s["jobs"][code], "Истопник")
        self.assertEqual(s["workplaces"]["roles"]["stoker"]["site"], "camp-craft")
        self.assertEqual(s["workplaces"]["roles"][code]["site"], "camp-industry")
        self.assertEqual(s["construction"]["plans"][code]["name"], "Котельная")
        self.assertNotEqual(s["construction"]["plans"]["stoker"]["name"], "Котельная")
        once = deepcopy(s)
        city.migrate(s)
        self.assertEqual(once, s)

    def test_name_conflict_keeps_the_old_craft_and_uses_a_free_stoker_name(self):
        s = self.create_and_open("create other Истопник wood energy", "other")
        recipe = deepcopy(s["recipes"]["other"])
        city.migrate(s)
        self.assertEqual(s["builtins"]["stoker"], "stoker")
        self.assertEqual(s["jobs"]["other"], "Истопник")
        self.assertEqual(s["recipes"]["other"], recipe)
        self.assertNotEqual(s["jobs"]["stoker"], "Истопник")
        self.assertTrue(s["jobs"]["stoker"].startswith("Истопник-"))
        self.assertEqual(s["workplaces"]["roles"]["other"]["site"], "camp-craft")
        self.assertEqual(s["workplaces"]["roles"]["stoker"]["site"], "camp-industry")
        once = deepcopy(s)
        city.migrate(s)
        self.assertEqual(once, s)

    def test_user_owned_catalog_recipe_with_the_same_shape_is_preserved(self):
        s = self.master_like()
        template = production.read_catalog(economy.CATALOG)["stoker"]
        self.assertTrue(production.register(s, "stoker", template, creator="1"))
        s["people"]["1"].update(role="stoker", level=2, staff=True, skills=["stoker"])
        city.construction.configure(s)
        city.migrate(s)
        self.assertNotEqual(s["builtins"]["stoker"], "stoker")
        self.assertEqual(s["recipes"]["stoker"], template)
        self.assertEqual(s["creators"]["stoker"], "1")

    def test_builtin_stoker_moves_from_the_camp_to_a_completed_boiler(self):
        s = city.new_city()
        code = s["builtins"]["stoker"]
        s["people"]["1"] = city.person("Stoker", code, local=False, level=2, staff=True)
        workplaces.publish(s)
        self.assertEqual(s["workplaces"]["roles"][code]["site"], "camp-industry")
        self.assertEqual(s["workplaces"]["roles"][code]["proposal"], "propose stoker F2")
        self.assertEqual(s["workplaces"]["assignments"]["1"], "camp-industry")
        plan = construction.design(code, "Котельная")
        plan.update(name="Котельная", role=code, author="2", login="Author",
                    opened=1, last=1, progress=9, work=3, idle=12,
                    contributors={}, stage_contributors={}, completed=1)
        s["initiatives"]["F2"] = plan
        land.refresh(s)
        workplaces.publish(s)
        info = s["workplaces"]["roles"][code]
        self.assertEqual(info["site"], "site-f2")
        self.assertEqual(info["ready"], ["F2"])
        self.assertFalse(info["temporary"])
        self.assertEqual(s["workplaces"]["assignments"]["1"], "site-f2")
        self.assertEqual(workplaces.address(s, "site-f2"), "Котельная · F2")
        self.assertTrue(any("Котельная · F2" in line for line in workplaces.board(s)))

    def test_plain_city_uses_the_normal_code_and_sync_is_stable(self):
        s = city.new_city()
        self.assertEqual(s["builtins"]["stoker"], "stoker")
        once = deepcopy(s)
        city.migrate(s)
        self.assertEqual(once, s)
        city.advance(s, [], "sync", NOW)
        saved = deepcopy(s)
        city.advance(s, [], "sync", NOW)
        self.assertEqual(saved, s)

    def test_saved_claims_survive_migration_and_settle_once(self):
        s = self.create_and_open("create stoker Альфа wood energy", "stoker")
        s["opened"] = "2026-01-01T00:00:00Z"
        s["clock"] = dict(period_hours=4, last_boundary="2026-01-01T00:00:00Z",
                          next_boundary="2026-01-01T04:00:00Z")
        comment = post(1, "work", 1, 91)
        comment["created_at"] = s["opened"]
        comment["updated_at"] = s["opened"]
        city.advance(s, [comment], "sync", s["opened"])
        self.assertEqual(s["claimed"], {"1": 91})
        self.assertEqual(s["people"]["1"]["action"], "work")
        due = s["clock"]["next_boundary"]
        city.advance(s, [], "tick", due)
        once = deepcopy(s)
        self.assertEqual(s["history"][-1]["moves"], {"1": 91})
        city.advance(s, [], "tick", due)
        self.assertEqual(once, s)


if __name__ == "__main__":
    unittest.main()
