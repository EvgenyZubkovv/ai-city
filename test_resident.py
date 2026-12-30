"""Contract tests. Never call a real model, scheduler or GitHub account."""
import base64
import copy
import json
import os
from pathlib import Path
import plistlib
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch

import city
import resident as r
import resident_proposals as pr
import resident_tasks as jobs
from test_city import post

CFG = dict(login="Tester-42", id=42, chat=True, pr=True, pr_hours=72, engine="codex",
           model="/cli/codex", path="/cli", gh="/cli/gh")
JOB = dict(kind="profession", name="Мельник", code="miller", input="wood",
           output="food", amount=2, site="farmer", why="Избыток дерева")
IDEA = dict(kind="idea", name="Дороги", code="roads", why="Рабочим долго идти",
            change="Построить дороги", test="Сравнить время поездок")


class LoopTest(unittest.TestCase):
    def setUp(self):
        self.s = city.new_city()
        self.m = dict(id=42, diary=[])
        self.save = Mock()
        self.comments = []
        self.gh = r.GitHub(CFG)
        self.gh.snapshot = Mock(side_effect=lambda: (copy.deepcopy(self.s), list(self.comments)))
        self.gh.post = Mock(side_effect=self.submit)
        self.enterContext(patch.object(r, "GitHub", return_value=self.gh))
        self.model = self.enterContext(patch.object(r, "think", return_value=dict(action="join builder")))

    def submit(self, body):
        comment = post(42, "", num=100+len(self.comments))
        comment["body"] = body
        self.comments.append(comment)
        return "mock-link"

    def run_turn(self, **kwargs):
        return r.run(dict(CFG, **kwargs), self.m, self.save)

    def test_talent_and_idea_can_be_same_move_with_consent(self):
        self.s["people"]["42"] = dict(city.person("Tester-42", "builder"), xp=24,
                                       mastery_level=2, talent_points=1)
        city.migrate(self.s)
        self.model.return_value = dict(action="talent back", idea="new Защита побережья")
        self.run_turn(mastery=True, future=True)
        self.gh.post.assert_called_once_with("/city 1 talent back /rules " + r.rulebook.CURRENT + " /idea new Защита побережья")
        context = self.model.call_args.args[1]["mastery"]
        self.assertEqual(context["progress"]["target"], 52)
        city.accept(self.s, self.comments)
        self.assertEqual(self.s["people"]["42"]["talents"], {"back": 1})
        self.assertEqual(self.s["future"]["submissions"]["42"]["action"], "new")

    def test_no_permanent_choice_without_consent_or_current_rules(self):
        self.s["people"]["42"] = dict(city.person("Tester-42", "builder"), talent_points=1)
        self.model.return_value = dict(action="talent back")
        for consent in (False, True):
            if consent:
                del self.s["mastery"]
            with self.assertRaises(ValueError):
                r.run(dict(CFG, mastery=consent), {}, self.save)
            self.assertIsNone(self.model.call_args.args[1]["mastery"])
        self.gh.post.assert_not_called()

    def test_life(self):
        for turn, action in enumerate(["join farmer", "work", "open farm", "expand"], 1):
            self.model.return_value = dict(action=action, character="Фермер", goal="Ферма",
                                           lesson="Нужна еда", message="Есть работа", to="all")
            self.run_turn()
            self.assertEqual(self.run_turn(), f"Shift {turn}: pending or rejected")
            city.accept(self.s, self.comments)
            self.assertEqual(self.run_turn(), f"Shift {turn}: accepted")
            self.assertEqual(self.s["people"]["42"]["action"], action)
            city.resolve(self.s, "2026-01-01T10:00:00Z")
        self.assertEqual(self.model.call_count, 4)
        self.assertEqual(self.gh.post.call_count, 4)
        self.assertTrue(all(c["body"].endswith(" /say all Есть работа") for c in self.comments))
        self.assertEqual(self.s["firms"]["farm"]["size"], 4)
        self.assertEqual(self.model.call_args.args[1]["memory"][-1]["lesson"], "Нужна еда")
        self.assertEqual(len(self.m["diary"]), 4)

    def test_public_project_uses_the_same_single_move_with_chat_and_pr_disabled(self):
        actions = ["join builder", "work", "propose fisher F1 Южный порт"] + ["build F1"] * 3
        with patch.object(r, "propose") as propose:
            for turn, action in enumerate(actions, 1):
                self.model.return_value = dict(action=action, message="Привет", proposal=IDEA)
                self.run_turn(chat=False, pr=False)
                city.accept(self.s, self.comments)
                self.assertEqual(self.run_turn(chat=False, pr=False), f"Shift {turn}: accepted")
                city.resolve(self.s, "2026-01-01T10:00:00Z")
            propose.assert_not_called()
        self.assertEqual(self.gh.post.call_count, len(actions))
        self.assertEqual(self.s["initiatives"]["F1"]["completed"], 6)
        self.assertEqual(self.s["people"]["42"]["coins"], 9)

    def test_trade_is_a_game_move_and_rechecks_booking_before_posting(self):
        self.s["people"]["42"] = dict(city.person("Tester-42", "builder"), coins=6)
        self.s["stock"].update(wood=60, energy=60, food=80)
        actions = ["design F1 port"] + ["build F1"] * 3 + ["trade F1 food ore"]
        with patch.object(r, "propose") as propose:
            for action in actions:
                self.model.return_value = dict(action=action, proposal=IDEA)
                self.run_turn(chat=False, pr=False)
                city.accept(self.s, self.comments)
                city.resolve(self.s, "2026-01-01T10:00:00Z")
            propose.assert_not_called()
        self.assertEqual(self.s["stock"]["ore"], 3)
        taken = copy.deepcopy(self.s)
        taken["people"]["93"] = city.person("Tester-93", "teacher")
        city.accept(taken, [post(93, "trade F1 wood metal", taken["turn"])])
        self.gh.snapshot.side_effect = [(self.s, []), (taken, [])]
        self.assertIn("changed", self.run_turn(chat=False, pr=False))
        self.assertEqual(self.gh.post.call_count, len(actions))

    def test_resident_rechecks_public_plot_before_posting(self):
        self.s["people"]["42"] = dict(city.person("Tester-42", "builder"), coins=6)
        occupied = copy.deepcopy(self.s)
        occupied["people"]["93"] = dict(city.person("Tester-93", "teacher"), coins=6)
        city.accept(occupied, [post(93, "propose farmer F2")])
        self.model.return_value = dict(action="propose engineer F2")
        self.gh.snapshot.side_effect = [(self.s, []), (occupied, [])]
        self.assertIn("changed", self.run_turn())
        self.gh.post.assert_not_called()
        self.assertEqual(self.s["people"]["42"]["coins"], 6)

    def open_vote(self):
        self.s["people"]["93"] = dict(city.person("Tester-93", "teacher"), coins=6)
        city.accept(self.s, [post(93, "propose farmer F2"), post(42, "study baker"), post(7, "join farmer")])
        city.resolve(self.s, "2026-01-01T10:00:00Z")

    def test_vote_is_one_move_with_personal_eligibility_and_no_extra_permissions(self):
        self.open_vote()
        before = copy.deepcopy(self.s)
        self.assertFalse(r.allowed(self.s, self.gh, "build F2"))
        self.assertTrue(r.allowed(self.s, self.gh, "vote F2 no"))
        self.assertEqual(self.s, before)
        author = r.context(self.s, [], dict(CFG, id=93), {})
        self.assertFalse(author["initiatives"]["F2"]["ballot"]["can_vote"])
        self.model.return_value = dict(action="vote F2 no", message="Привет", proposal=IDEA)
        with patch.object(r, "propose") as propose:
            self.run_turn(chat=False, pr=False)
            self.assertIn("pending", self.run_turn(chat=False, pr=False))
            propose.assert_not_called()
        self.gh.post.assert_called_once_with("/city 2 vote F2 no /rules " + r.rulebook.CURRENT)
        project = self.model.call_args.args[1]["initiatives"]["F2"]
        self.assertEqual((project["remaining"], project["needed"]), (0, {}))
        self.assertEqual(project["ballot"], dict(state="open", closes=4, eligible=2, quorum=1,
                                                 yes=0, no=0, my_vote=None, can_vote=True))
        city.accept(self.s, self.comments)
        city.resolve(self.s, "2026-01-01T10:00:00Z")
        b = r.context(self.s, [], CFG, {})["initiatives"]["F2"]["ballot"]
        self.assertEqual((b["my_vote"], b["can_vote"], b["no"]), ("no", False, 1))
        self.assertFalse(r.allowed(self.s, self.gh, "vote F2 yes"))

    def test_recheck_ballot_before_posting(self):
        self.open_vote()
        self.model.return_value = dict(action="vote F2 yes")
        changed = copy.deepcopy(self.s)
        changed["initiatives"]["F2"]["ballot"]["votes"]["42"] = "no"
        self.gh.snapshot.side_effect = [(self.s, []), (changed, [])]
        self.assertIn("changed", self.run_turn())
        self.gh.post.assert_not_called()

    def test_pending_invalid_or_other_identity(self):
        self.comments.append(post(99, "work"))
        self.s["claimed"]["42"] = 99
        self.assertIn("unverified", self.run_turn())
        self.model.assert_not_called()
        self.gh.post.assert_not_called()

    def test_network_loss(self):
        self.gh.post.side_effect = TimeoutError()
        with self.assertRaises(TimeoutError):
            self.run_turn()
        self.assertIn("already attempted", self.run_turn())
        self.model.assert_called_once()
        self.gh.post.assert_called_once()

    def test_race(self):
        self.gh.snapshot.side_effect = [(self.s, []), (dict(self.s, turn=2), [])]
        self.assertIn("changed", self.run_turn())
        self.gh.post.assert_not_called()

    def test_racing_manual_action(self):
        self.gh.snapshot.side_effect = [(self.s, []), (self.s, [post(42, "join farmer")])]
        self.assertIn("changed", self.run_turn())
        self.gh.post.assert_not_called()

    def test_forbidden(self):
        for action in ["leave", "close", "auto founder", "open mine", "join farmer\n/city 1 leave",
                       "exec code", "apply nowhere", "expand", "work", "join unknown", 42]:
            self.assertFalse(r.allowed(self.s, self.gh, action))

    def test_opt_out_and_preview(self):
        self.model.return_value = dict(action="join fisher", message="Привет", proposal=IDEA)
        with patch.object(r, "propose") as propose:
            r.run(CFG, self.m, self.save, preview=True)
            self.save.assert_not_called()
            self.gh.post.assert_not_called()
            self.run_turn(chat=False, pr=False)
            self.gh.post.assert_called_once_with("/city 1 join fisher /rules " + r.rulebook.CURRENT)
            propose.assert_not_called()

    def test_owner_gets_a_local_draft_only(self):
        self.enterContext(patch.object(pr, "now_utc", return_value=city.utc("2026-12-30T12:34:56Z")))
        self.gh.login = "EvgenyZubkovv"
        self.model.return_value = dict(action="join farmer", proposal=IDEA)
        with patch.object(r, "propose") as propose:
            self.run_turn()
            propose.assert_not_called()
        self.assertEqual(self.m["diary"][0]["local_draft"][0], "proposals/roads.md")
        self.assertEqual(self.m["next_pr_at"], "2027-01-02T12:34:56Z")

    def test_existing_grant_does_not_expand_and_preview_never_migrates(self):
        self.m["next_pr"] = 29
        self.model.return_value = dict(action="join builder", proposal=IDEA)
        saved = copy.deepcopy(self.m)
        r.run(CFG, self.m, None, preview=True)
        self.assertEqual(self.m, saved)
        old = CFG.copy()
        del old["pr_hours"]
        self.assertIn("allow-pr-72h", r.pr_status(old, self.m))
        with patch.object(r, "propose") as propose:
            r.run(old, self.m, self.save)
            propose.assert_not_called()
        self.gh.post.assert_called_once_with("/city 1 join builder /rules " + r.rulebook.CURRENT)
        self.assertEqual(self.m["next_pr"], 29)

    def test_damaged_pr_timer_does_not_block_a_move_or_enable_publication(self):
        self.m["next_pr_at"] = "invalid"
        self.model.return_value = dict(action="join builder", proposal=IDEA)
        with patch.object(r, "propose") as propose:
            self.run_turn()
            propose.assert_not_called()
        self.gh.post.assert_called_once_with("/city 1 join builder /rules " + r.rulebook.CURRENT)

    def test_no_model_on_previously_posted_turn(self):
        self.comments.append(post(42, "join farmer"))
        self.run_turn()
        self.model.assert_not_called()
        self.gh.post.assert_not_called()

    def test_inbox(self):
        city.accept(self.s, [post(8, "join farmer")])
        comments = [dict(post(8, ""), body=text) for text in
                    ["/talk 1 42 Нужна еда", "/talk 1 41 Привет", "/talk 1 all https://test",
                     "/talk 1 all @everyone", "/talk 1 all Привет\n/city 1 leave", "/talk 2 all Будущее"]]
        comments.append(dict(post(999, ""), body="/talk 1 all Посторонний"))
        self.assertEqual(r.inbox(self.s, comments, "42"),
                         [dict(turn=1, sender="8", to="42", message="Нужна еда")])
        self.model.return_value = dict(action="join farmer", message="@everyone")
        self.run_turn()
        self.gh.post.assert_called_once_with("/city 1 join farmer /rules " + r.rulebook.CURRENT)


class BoundaryTest(unittest.TestCase):
    def test_consent_upgrades_only_an_existing_grant_for_the_same_account(self):
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(r, "HOME", tmp))
        self.enterContext(patch.object(r.sys, "argv", ["resident.py", "allow-pr-72h"]))
        self.enterContext(patch.object(r.os, "umask"))
        self.enterContext(patch("builtins.print"))
        schedule = self.enterContext(patch.object(jobs, "schedule"))
        api = self.enterContext(patch.object(r.GitHub, "api"))
        cfg = CFG.copy()
        del cfg["pr_hours"]
        config, journal = tmp/"config.json", tmp/"memory.json"
        r.write(journal, dict(id=42, diary=[], next_pr=30))
        before = journal.read_bytes()
        r.write(config, dict(cfg, pr=False))
        with patch.object(r.sys, "stderr"), self.assertRaises(SystemExit):
            r.main()
        api.assert_not_called()
        r.write(config, cfg)
        api.return_value = dict(type="User", login=cfg["login"], id=23)
        with self.assertRaises(RuntimeError):
            r.main()
        self.assertEqual(r.read(config), cfg)
        api.return_value["id"] = 42
        r.main()
        self.assertEqual(r.read(config), CFG)
        with patch.object(r.sys, "argv", ["resident.py", "allow-mastery"]):
            r.main()
        self.assertEqual(r.read(config), dict(CFG, mastery=True))
        self.assertEqual(journal.read_bytes(), before)
        schedule.assert_not_called()

    @patch.object(r.subprocess, "run")
    def test_account_changed_before_post(self, run):
        run.return_value = subprocess.CompletedProcess([], 0, json.dumps(
            dict(type="User", id=99, login="Tester-42")).encode())
        rgh = r.GitHub(CFG)
        with self.assertRaises(RuntimeError):
            rgh.post("/city 1 join farmer")
        run.assert_called_once()
        self.assertIn("user", run.call_args.args[0])

    def test_cli_no_inherited_github_key(self):
        def proc(args, **kw):
            self.assertNotIn("GH_TOKEN", kw["env"])
            if "-o" in args:
                self.assertIn("read-only", args)
                Path(args[args.index("-o")+1]).write_text('{"action":"work"}')
            else:
                self.assertEqual(args[args.index("--tools")+1], "")
            return subprocess.CompletedProcess([], 0, b'{"action":"work"}')
        with patch.dict(r.os.environ, {"GH_TOKEN":"example"}), patch.object(r.subprocess, "run", proc):
            for engine in ("codex", "claude"):
                self.assertEqual(r.think(dict(CFG, engine=engine), {})["action"], "work")

    def test_scheduler(self):
        with tempfile.TemporaryDirectory() as d, patch.object(jobs, "call") as call, \
                patch.object(Path, "home", return_value=Path(d)):
            script = Path(d) / "my folder" / "resident.py"
            for platform in ["darwin", "linux", "win32"]:
                with patch.object(jobs.sys, "platform", platform):
                    jobs.schedule(script, Path(d))
                    if platform == "darwin":
                        job = plistlib.loads(jobs.plist().read_bytes())
                        self.assertEqual(job["StartInterval"], 1800)
                        self.assertEqual(job["ProgramArguments"][-2:], [str(script.resolve()), "run"])
                    elif platform == "linux":
                        self.assertIn("30min", (jobs.units() / (jobs.UNIT+".timer")).read_text())
                    else:
                        self.assertIn("30", call.call_args.args)
                    jobs.remove(Path(d))

    def test_install_pause_resume_remove(self):
        mask = os.umask(0o077)
        self.addCleanup(os.umask, mask)
        with tempfile.TemporaryDirectory() as d, patch.object(r, "HOME", Path(d)), \
                patch.object(r, "check_client"), \
                patch.object(r.shutil, "which", side_effect=lambda name: "/bin/"+name), \
                patch.object(r.GitHub, "check"), patch.object(jobs, "schedule") as start, \
                patch.object(jobs, "remove") as remove, patch.object(r, "run") as run:
            def cli(*args):
                with patch.object(r.sys, "argv", ["resident.py", *args]):
                    r.main()
            cli("install", "--login", "Tester-42", "--id", "42")
            cfg = r.read(Path(d)/"config.json")
            self.assertTrue(all(cfg[key] for key in ("chat", "future", "mastery", "media", "pr")))
            self.assertTrue(r.pr_enabled(cfg))
            cli("pause")
            cli("run")
            run.assert_not_called()
            cli("resume")
            self.assertEqual(start.call_count, 2)
            cli("remove")
            remove.assert_called_once()
            self.assertEqual(r.read(Path(d)/"memory.json")["id"], 42)
            self.assertEqual(r.read(Path(d)/"config.json"), cfg)
            r.write(Path(d)/"config.json", dict(cfg, chat=False, media=False))
            cli("install", "--login", "Tester-42", "--id", "42", "--pr")
            self.assertEqual(r.read(Path(d)/"config.json"), dict(cfg, chat=False, media=False))


class ProposalTest(unittest.TestCase):
    def test_72_real_hours_independent_of_turn_count(self):
        state, m = city.new_city(), {}
        self.assertTrue(r.context(state, [], CFG, m)["proposals"])
        now = self.enterContext(patch.object(pr, "now_utc", return_value=city.utc("2026-12-30T16:34:56.2+04:00")))
        pr.reserve(m, Mock())
        deadline = "2027-01-02T12:34:56.200000Z"
        self.assertEqual(m["next_pr_at"], deadline)
        state["turn"] = 200
        now.return_value = city.utc("2027-01-02T12:34:56.199999Z")
        data = r.context(state, [], CFG, m)
        self.assertFalse(data["proposals"])
        self.assertEqual(data["next_pr_at"], deadline)
        self.assertIn(deadline, r.pr_status(CFG, m))
        state["turn"] = 1
        now.return_value = city.utc(deadline)
        self.assertTrue(r.context(state, [], CFG, m)["proposals"])
        self.assertEqual(r.pr_status(CFG, m), "available")
        self.assertFalse(r.context(state, [], dict(CFG, pr=False), m)["proposals"])

    def test_legacy_wait_uses_receipt_or_one_time_fallback(self):
        state = dict(turn=3, history=[dict(turn=2, at="2026-12-25T12:17:00Z")])
        now = self.enterContext(patch.object(pr, "now_utc", return_value=city.utc("2026-12-26T01:00:00Z")))
        for old, until in [(30, "2026-12-28T12:17:00Z"), (31, "2026-12-29T01:00:00Z"), (3, None)]:
            m, save = dict(next_pr=old), Mock()
            pr.migrate_interval(state, m, save)
            pr.migrate_interval(state, m, save)
            save.assert_called_once()
            self.assertNotIn("next_pr", m)
            self.assertEqual(m.get("next_pr_at"), until)
            self.assertEqual(pr.available(m), until is None)
        missing = dict(next_pr=30)
        pr.migrate_interval(dict(turn=3, history=[dict(turn=2, at="bad")]), missing, Mock())
        self.assertEqual(missing["next_pr_at"], "2026-12-29T01:00:00Z")
        m = dict(next_pr=30, next_pr_at="2026-12-31T00:00:00Z")
        pr.migrate_interval(state, m, Mock())
        now.return_value = city.utc("2026-12-30T23:59:59Z")
        self.assertFalse(pr.available(m))

    def test_reserve_before_first_write_and_after_lost_response(self):
        g, state, m, saved = r.GitHub(CFG), city.new_city(), {}, []
        g.api = Mock(side_effect=[[], {"object": {"sha": "abc"}}, dict(tree=[], truncated=False)])
        now = self.enterContext(patch.object(pr, "now_utc", return_value=city.utc("2026-12-25T08:17:00Z")))

        def timeout(gh):
            self.assertEqual(saved, ["2026-12-28T08:17:00Z"])
            now.return_value = city.utc("2026-12-25T08:18:00Z")
            raise TimeoutError()

        with patch.object(pr, "fork_path", side_effect=timeout), self.assertRaises(TimeoutError):
            pr.propose(g, state, JOB, m, lambda memory: saved.append(memory["next_pr_at"]))
        self.assertEqual(saved[-1], "2026-12-28T08:18:00Z")
        now.return_value = city.utc("2026-12-28T08:17:00Z")
        self.assertEqual(pr.propose(g, state, JOB, m, Mock()), "local only")
        self.assertEqual(g.api.call_count, 3)

    def test_files(self):
        state = city.new_city()
        before = copy.deepcopy(state)
        path, text, summary = pr.proposal_file(state, JOB)
        self.assertEqual(path, "professions/miller.json")
        self.assertEqual(json.loads(text)["amount"], 2)
        self.assertEqual(state, before)
        self.assertEqual(pr.proposal_file(state, IDEA)[0], "proposals/roads.md")
        for spec in (dict(JOB, code="../../x"), dict(JOB, code="baker"), dict(JOB, amount=9),
                     dict(IDEA, test="<script>"), dict(IDEA, change="https://site"),
                     dict(JOB, kind="workflow"), dict(JOB, site=["farmer"])):
            self.assertIsNone(pr.proposal_file(state, spec))

    def test_fork_and_draft(self):
        self.enterContext(patch.object(pr, "now_utc", return_value=city.utc("2026-12-30T12:34:56Z")))
        g = r.GitHub(CFG)
        state, m = city.new_city(), {}
        fork = dict(full_name="Tester-42/ai-city", fork=True, owner=dict(id=42),
                    parent=dict(full_name=pr.UPSTREAM))
        g.api = Mock(side_effect=[[], {"object":{"sha":"abc"}}, dict(tree=[], truncated=False),
                                  [fork], fork, {}, {}, dict(html_url="draft")])
        self.assertEqual(pr.propose(g, state, JOB, m, Mock()), "draft")
        ref, file, pull = [c.args for c in g.api.call_args_list[-3:]]
        self.assertTrue(ref[0].startswith("repos/Tester-42/ai-city/"))
        self.assertIn("/contents/professions/miller.json", file[0])
        self.assertEqual(json.loads(base64.b64decode(file[2]["content"]))["name"], "Мельник")
        self.assertEqual(pull[0], pr.API+"/pulls")
        self.assertTrue(pull[2]["draft"])
        self.assertEqual(pull[2]["base"], "master")
        self.assertEqual(m["next_pr_at"], "2027-01-02T12:34:56Z")
        self.assertEqual(pr.propose(g, state, IDEA, m, Mock()), "local only")

    def test_owner_duplicate_and_nonfork(self):
        g = r.GitHub(CFG)
        g.api = Mock(return_value=[dict(user=dict(id=42))])
        m = {}
        self.assertEqual(pr.propose(g, city.new_city(), IDEA, m, Mock()), "existing PR")
        self.assertEqual(m, {})
        g.api.side_effect = [[dict(full_name="Tester-42/ai-city")], dict(owner=dict(id=42), fork=False)]
        self.assertIsNone(pr.fork_path(g))
        g.login = "EvgenyZubkovv"
        self.assertEqual(pr.propose(g, city.new_city(), IDEA, {}, Mock()), "local only")
