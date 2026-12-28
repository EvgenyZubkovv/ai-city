"""Civic turns use the same public protocol as real participants, without any API access."""
from copy import deepcopy
from itertools import combinations
import base64
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import city
import engine_lab
import future
import land
import resident
import resident_proposals
from test_city import post
from test_facilities import NOW

SHIP = "craft u-shipwright Судостроитель builder wood:3,energy:1 u-ship:1 Судно"


class FutureTest(unittest.TestCase):
    def setUp(self):
        self.s = city.new_city()
        self.s["people"].clear()
        self.s["stock"].update(food=150, energy=150, wood=150)
        for n in (1, 2):
            self.s["people"][str(n)] = dict(city.person(f"Tester-{n}", "teacher"), coins=20)
        self.f = self.s["future"]
        self.ideas = self.f["ideas"]

    def send(self, n, extra="", action="work", ok=True):
        turn = self.s["turn"]
        c = post(n, action + (" /idea " + extra if extra else ""), turn, turn * 100 + n)
        city.accept(self.s, [c, c])
        self.assertEqual(self.s["claimed"].get(str(n)), c["id"], (turn, action))
        if extra:
            self.assertEqual(self.f["submissions"][str(n)]["action"] != "invalid", ok, extra)
        return c

    def close(self):
        city.resolve(self.s, NOW)
        return self.s["history"][-1]

    def approve(self, spec):
        code = f'I-{self.f["next_id"]}'
        self.send(1, f"new Проект номер {self.f['next_id']}")
        self.send(2)
        self.close()
        self.send(1, f"poll {code} {spec}")
        self.close()
        self.send(2, f"vote {code} yes")
        for _ in range(3):
            self.close()
            if self.ideas[code]["state"] != "ballot":
                break
        self.assertEqual(self.ideas[code]["ballot"]["state"], "passed")
        return code

    def test_move_plan_and_idea_can_coexist_without_bonus(self):
        control = deepcopy(self.s)
        self.send(1, "new Исследовать океан", "work /plan work")
        city.accept(control, [post(1, "work /plan work", 1, 101)])
        self.assertEqual(self.f["submissions"]["1"]["id"], "I-1")
        city.accept(self.s, [post(1, "work /idea new Второй запрос", 1, 222)])
        self.assertEqual(len(self.ideas), 1)
        self.close()
        city.resolve(control, NOW)
        for k in ("treasury", "people", "stock", "planning", "progress"):
            self.assertEqual(control[k], self.s[k], k)
        self.assertIn("Исследовать океан", city.board(self.s))

    def test_bad_text_isolated_from_primary_action(self):
        for invalid in ("new <svg>", "new @someone", "new x.com", "new " + "а" * 181,
                        "new Текст /idea new Второй", "vote I-7 yes", "new [link](url)"):
            self.send(1, invalid, ok=False)
            self.assertEqual(self.close()["moves"].keys(), {"1"})
            self.assertFalse(self.ideas)

    def test_identity_edits_and_invalid_base_move(self):
        c = post(1, "work /idea new Водопровод")
        city.accept(self.s, [dict(c, updated_at=NOW), dict(c, user=dict(c["user"], type="Bot")),
                             post(2, "build F1 /idea new Рынок"), post(1, "work /idea new Идея\n/city 1 work")])
        self.assertFalse(self.ideas)
        self.assertFalse(self.s["claimed"])

    def test_merge_discussion_and_keep_attribution(self):
        self.send(1, "new Водный транспорт")
        self.send(2, "new Переправа")
        self.close()
        self.send(2, "reply I-1 Можно начать с плота")
        self.send(1, "merge I-2 I-1", ok=False)
        self.close()
        self.send(1, "new водный  ТРАНСПОРТ", ok=False)
        self.send(2, "support I-1")
        self.close()
        self.send(1, "reply I-2 Нужен мост")
        self.close()
        self.send(2, "merge I-2 I-1")
        self.assertEqual(self.ideas["I-1"]["supporters"], ["2"])
        self.assertEqual(self.ideas["I-1"]["sources"][0]["author"], "2")
        self.assertEqual(self.ideas["I-1"]["sources"][0]["replies"][0]["text"], "Нужен мост")
        self.assertEqual(self.ideas["I-2"]["into"], "I-1")
        self.assertEqual(self.ideas["I-1"]["replies"][0]["text"], "Можно начать с плота")

    def test_no_self_vote_no_quorum_and_expiration(self):
        self.send(1, "new Помост на сваях")
        self.send(2)
        self.close()
        self.send(2, "poll I-1 coast Пляж", ok=False)
        self.send(1, "poll I-1 coast Пляж")
        self.close()
        self.send(1, "vote I-1 yes", ok=False)
        self.send(3, "vote I-1 yes", "join farmer", ok=False)
        for _ in range(3):
            self.close()
        self.assertEqual(self.ideas["I-1"]["ballot"]["state"], "no_quorum")
        self.assertFalse(self.f["regions"])
        self.send(1, "new Площадь у воды")
        for _ in range(13):
            self.close()
        self.assertEqual(self.ideas["I-2"]["state"], "expired")

    def test_no_electorate_and_no_replay_after_migration(self):
        self.send(1, "new Завод")
        self.close()
        self.send(1, "poll I-1 " + SHIP)
        self.close()
        self.assertEqual(self.ideas["I-1"]["ballot"]["state"], "no_voters")
        self.assertNotIn("u-ship", self.s["stock"])
        del self.s["future"]
        city.accept(self.s, [post(2, "work", 3, 302)])
        before = deepcopy(self.s)
        city.migrate(self.s)
        saved = deepcopy(self.s)
        del saved["future"]
        self.assertEqual(before, saved)
        self.assertEqual(self.close()["moves"], {"2": 302})

    def test_scarcity_and_goal_progress(self):
        code = self.approve("stock wood 153")
        self.assertEqual(self.ideas[code]["state"], "active")
        self.send(3, action="join forester")
        row = self.close()
        self.assertEqual(row["future"]["decisions"][code]["state"], "complete")
        self.assertNotIn("future", self.close())

    def test_no_arbitrary_code_or_inflation(self):
        for spec in (SHIP.replace("wood:3,energy:1", "food:1"), SHIP.replace("u-ship:", "food:"),
                     SHIP.replace("wood:3", "unknown:1"), SHIP.replace("builder", "nobody"),
                     SHIP.replace("u-ship:", "constructor:"), SHIP.replace("ship:1", "ship:8"),
                     "island food Вода", "engine ../bad Изменить правила", "coast <land>"):
            self.assertIsNone(future.goal(self.s, spec), spec)

    def test_pending_product_can_be_forecast_and_published_before_settlement(self):
        self.send(1, "new Изготовить судно")
        self.send(2)
        self.close()
        self.send(1, "poll I-1 " + SHIP)
        self.close()
        self.send(2, "vote I-1 yes")
        self.s["planning"]["forecast"] = city.forecast(self.s)
        self.assertEqual(self.s["planning"]["forecast"]["next"]["start"]["u-ship"], 0)
        self.assertIn("| Судно | 0 |", city.board(self.s))
        self.assertNotIn("u-ship", self.s["stock"])
        self.assertEqual(self.ideas["I-1"]["state"], "ballot")

    def test_contested_codes_only_register_once(self):
        self.send(1, "new Первый проект")
        self.send(2, "new Второй проект")
        self.close()
        for uid in (1, 2):
            self.send(uid, f"poll I-{uid} {SHIP}")
        self.close()
        self.send(1, "vote I-2 yes")
        self.send(2, "vote I-1 yes")
        self.close()
        self.assertEqual([x["state"] for x in self.ideas.values()], ["active", "conflict"])
        self.assertEqual(self.s["stock"]["u-ship"], 0)

    def test_production_then_crossing_then_building_on_new_land(self):
        a = self.approve(SHIP)
        self.send(3, action="join u-shipwright")
        produced = self.close()
        self.assertEqual(produced["change"]["u-ship"], 1)
        self.assertEqual(produced["mastery"]["1"]["sources"]["initiative"], 3)
        self.assertEqual(self.ideas[a]["state"], "complete")
        code = self.approve("island u-ship Ветровой")
        self.send(1, action="develop " + code)
        self.send(2, action="develop " + code)
        frozen = deepcopy(self.s)
        forecast = city.forecast(self.s)["current"]
        self.assertEqual(frozen, self.s)
        row = self.close()
        self.assertEqual(row["future"]["works"][code]["spent"], {"wood": 8, "energy": 5, "u-ship": 1})
        for uid in ("1", "2"):
            self.assertEqual(row["mastery"][uid]["sources"]["develop"], 2)
        self.assertEqual(self.s["stock"], forecast["end"])
        self.assertEqual(self.s["stock"]["u-ship"], 0)
        self.assertEqual(self.ideas[code]["goal"]["progress"], 2)
        for _ in range(3):
            self.send(1, action="develop " + code)
            crossing = self.close()
            self.assertFalse(crossing["future"]["works"][code]["spent"])
        for uid in ("1", "2"):
            self.assertEqual(crossing["mastery"][uid]["sources"]["initiative"], 3)
        self.assertFalse(future.can_develop(self.s, code))
        self.assertIn("J3", land.free_plots(self.s))
        self.assertEqual(self.s["construction"]["sites"]["J1"], "coast")
        self.assertEqual(self.s["construction"]["sites"]["J2"], "inland")
        self.send(1, action="propose u-shipwright J2 Верфь")
        self.send(2, action="open docks J3")
        saved = json.loads(json.dumps(self.s))
        city.migrate(self.s)
        self.assertEqual(self.s, saved)
        self.assertEqual(self.s["land"]["buildings"]["site-j2"]["plot"], "J2")

    def test_shortage_consumes_no_materials_or_work_and_no_salary(self):
        code = self.approve("coast Дюны")
        self.s["stock"]["wood"] = 5
        balance = self.s["people"]["1"]["coins"]
        self.send(1, action="develop " + code)
        view = city.forecast(self.s)["current"]
        self.assertIn("wood", view["risks"])
        row = self.close()["future"]["works"][code]
        self.assertEqual((row["work"], row["spent"], row["missing"]), (0, {}, {"wood": 1}))
        self.assertNotIn("1", self.s["history"][-1].get("mastery", {}))
        self.assertEqual(self.s["people"]["1"]["coins"], balance)
        self.assertEqual(self.s["stock"]["wood"], 5)

    def test_all_plots_have_distinct_stable_addresses(self):
        for kind, spec in future.RULES["territory"].items():
            for n in range(spec["limit"]):
                self.f["regions"][kind+str(n)] = land.region(kind, str(n), self.f["regions"])
        city.migrate(self.s)
        plots = self.s["land"]["plots"]
        self.assertEqual(len(plots), len(land.CATALOG["plots"]) + 27)
        for p, q in combinations(plots.values(), 2):
            distance = abs(p["x"]-q["x"]) + 2*abs(p["y"]-q["y"])
            self.assertGreaterEqual(2*distance, p["width"]+q["width"], (p, q))
        self.assertIsNone(future.goal(self.s, "island metal Дальний"))
        self.assertIsNone(future.goal(self.s, "coast Мыс"))

    def test_engine_review_is_data_until_merged(self):
        code = self.approve("engine tides Измерить эффект отливов")
        record = self.ideas[code]
        self.assertEqual(record["state"], "review")
        spec = dict(kind="engine", id=code, code="tides")
        path, text, _ = resident_proposals.proposal_file(self.s, spec)
        self.assertEqual(path, "proposals/engine-tides.md")
        self.assertIn("Измерить эффект отливов", text)
        self.assertIsNone(resident_proposals.proposal_file(self.s, dict(spec, code="../secret")))
        self.close()
        self.assertEqual(record["state"], "review")
        with patch.dict(future.IMPLEMENTED, {code: "tides"}):
            self.close()
        self.assertEqual(record["state"], "complete")

    def test_opt_in_and_old_snapshot(self):
        gh = SimpleNamespace(uid="1", login="Tester-1")
        value = "new Идея на завтра"
        cfg = {"future": True}
        def suffix(settings):
            return resident.attachment(self.s, gh, settings, "work", None, value)
        self.assertEqual(suffix(cfg), " /idea " + value)
        self.assertEqual(suffix({}), "")
        self.assertFalse(resident.allowed(self.s, gh, "work /idea " + value))
        self.assertFalse(self.ideas)
        self.f["rules"]["version"] += 1
        self.assertEqual(suffix(cfg), "")
        del self.s["future"]
        self.assertEqual(suffix(cfg), "")
        self.assertTrue(resident.allowed(self.s, gh, "work"))

    def test_resident_rechecks_public_idea_before_single_post(self):
        idea = "new Разведка берега"
        cfg = dict(id=1, login="Tester-1", chat=False, pr=False)
        changed = deepcopy(self.s)
        future.participate(changed, "2", idea)
        for enabled, latest, extra in ((True, self.s, " /idea " + idea), (True, changed, ""),
                                       (False, self.s, "")):
            gh = resident.GitHub(cfg)
            gh.snapshot = Mock(side_effect=[(self.s, []), (latest, [])])
            gh.post = Mock(return_value="local")
            memory = {}
            with patch.object(resident, "GitHub", return_value=gh), patch.object(
                    resident, "think", return_value=dict(action="work", plan="work", idea=idea)):
                resident.run(dict(cfg, future=enabled), memory, Mock())
            gh.post.assert_called_once_with("/city 1 work /plan work /rules " + resident.rulebook.CURRENT + extra)
            self.assertEqual("idea" in memory["diary"][0], bool(extra))

    def test_develop_needs_permission_for_move_and_plan(self):
        code = self.approve("coast Скалы")
        gh = SimpleNamespace(uid="1", login="Tester-1")
        for action, plan in [("work", "develop " + code), ("develop " + code, None)]:
            self.assertTrue(resident.allowed(self.s, gh, action, plan, True))
            self.assertFalse(resident.allowed(self.s, gh, action, plan))

    def test_large_world_uses_exact_blob_and_legacy_simulation(self):
        del self.s["future"]
        gh = resident.GitHub(dict(id=1, login="Tester-1"))
        sha = "a" * 40
        encoded = base64.b64encode(json.dumps(self.s).encode()).decode()
        gh.api = Mock(side_effect=[dict(id=1, login="Tester-1", type="User"),
                                   dict(sha=sha, encoding="none", content=""),
                                   dict(content=encoded), []])
        saved, _ = gh.snapshot()
        self.assertEqual(gh.api.call_args_list[2].args, (resident.API + "/git/blobs/" + sha,))
        city.resolve(saved, NOW)
        self.assertEqual(saved["turn"], 2)
        self.assertNotIn("future", self.s)

    def test_offline_review_requires_a_new_test_and_engine_change(self):
        code = self.approve("engine tides Измерить эффект отливов")
        item = self.ideas[code]
        with tempfile.TemporaryDirectory() as folder, patch.object(engine_lab, "isolated") as runner:
            work = Path(folder) / "tides"
            engine_lab.prepare(work, code, item)
            self.assertIn("Измерить эффект", (work / "TASK.md").read_text(encoding="utf-8"))
            self.assertFalse((work / "state.json").exists())
            self.assertFalse((work / ".git").exists())
            with self.assertRaisesRegex(ValueError, "new regression"):
                engine_lab.verify(work, code, item)
            (work / "test_engine_tides.py").write_text("import unittest\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "engine change"):
                engine_lab.verify(work, code, item)
            (work / "resident.py").write_text("pass\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Unexpected change"):
                engine_lab.verify(work, code, item)
            runner.assert_not_called()
