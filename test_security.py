"""No remote, tokens, resident tasks or real state. Exercise the reader/writer boundary."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import city
from security import guard, vault
from test_city import post


NOW = "2026-01-01T04:02:00Z"


class WorldTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.s = city.new_city()
        self.s["opened"] = NOW
        city.advance(self.s, [], "sync", NOW)
        city.accept(self.s, [post(1, "join miner", num=321), post(2, "study builder", num=322)])
        self.assertEqual(len(self.s["claimed"]), 2)
        guard.validate(self.s)

    def settle(self):
        s = deepcopy(self.s)
        city.advance(s, [], "tick", self.s["clock"]["next_boundary"])
        s["revision"] += 1
        guard.validate(s)
        guard.transition(self.s, s)
        return s

    def files(self, s):
        return {"CITY.md": city.board(s).encode(), "state.json": json.dumps(s).encode()}

    def test_artifact_replay_and_race(self):
        s = self.settle()
        base, stage, receipt = [self.home/name for name in ("world", "stage", "receipt")]
        guard.pair(self.files(self.s), base)
        guard.pair(self.files(s), stage)
        script = [sys.executable, "-I", "-B", guard.__file__]
        seal = subprocess.check_output([*script, "stage", stage, "--candidate", receipt]).decode().strip()
        publish = [*script, "publish", base, "--candidate", receipt, "--digest", seal]
        (receipt/"CITY.md").write_bytes(b"modified")
        self.assertNotEqual(subprocess.run(publish, capture_output=True).returncode, 0)
        self.assertEqual(guard.read(base), self.s)
        (receipt/"CITY.md").write_bytes((stage/"CITY.md").read_bytes())
        subprocess.run(publish, check=True)
        self.assertNotEqual(subprocess.run(publish, capture_output=True).returncode, 0)
        self.assertEqual(guard.read(base), s)
        for _ in range(3):
            again = deepcopy(s)
            city.advance(again, [], "tick", self.s["clock"]["next_boundary"])
            self.assertEqual(s, again)

    def test_bad_balances_files_missing_moves_and_early_close(self):
        s = self.settle()
        del s["history"][-1]["moves"]["1"]
        with self.assertRaises(ValueError):
            guard.transition(self.s, s)
        for field in ("available", "reserved"):
            broken = deepcopy(self.s)
            broken["treasury"][field] += 1
            with self.assertRaises(ValueError):
                guard.validate(broken)
        with self.assertRaises(ValueError):
            guard.pair({**self.files(self.s), "script.py": b"pass"}, None)
        with self.assertRaises(ValueError):
            guard.decode(b'{"turn":1,"turn":2}')
        owner = dict(type="User", id=116307698)
        sha = "a"*40
        comment = dict(user=owner, id=862, body="approve-close 1 "+sha, created_at=NOW, updated_at=NOW)
        guard.authorize("tick", sha, self.s, [], "", NOW)
        guard.authorize("sync", sha, self.s, [], "", NOW)
        guard.authorize("close", sha, self.s, [[comment]], "862", NOW)
        for c, at in [(dict(comment, user=dict(owner, id=22)), NOW), (dict(comment, body="close"), NOW),
                      (dict(comment, updated_at="edited"), NOW), (comment, "2026-01-01T04:13:00Z")]:
            with self.assertRaises(ValueError):
                guard.authorize("close", sha, self.s, [[c]], "862", at)
        for flag, tip in [("", sha), ("0", sha), ("862", "f"*40)]:
            with self.assertRaises(ValueError):
                guard.authorize("close", tip, self.s, [[comment]], flag, NOW)

    def test_reject_bad_orders_contracts_votes_and_progress(self):
        for corruption in ("order", "contract", "ballot", "site", "xp"):
            s = deepcopy(self.s)
            if corruption == "order":
                s["market"]["orders"]["1"] = dict(remaining=3, price=1, quantity=2, opens=2, closes=3,
                                                     resource="food")
            elif corruption == "contract":
                s["media"]["channels"]["demo"] = {}
                s["firms"]["firm"] = dict(owner="1")
                s["media"]["ads"]["demo"] = dict(price=2, paid=3, opens=2, expires=3, firm="firm")
            elif corruption == "ballot":
                s["future"]["ideas"]["I-1"] = dict(ballot=dict(state="open", electorate=["1"], votes={"2":"yes"}))
            elif corruption == "site":
                s["initiatives"]["F1"] = dict(progress=5, work=2, stages=[{}, {}])
            else:
                s["people"]["1"]["xp"] = -1
            with self.subTest(case=corruption), self.assertRaises(ValueError):
                guard.validate(s)

    def test_offline_archive_missing_intermediate_recovery_and_corruption(self):
        repo, folder = self.home/"fixture", self.home/"vault"
        repo.mkdir()

        def run(*args):
            return subprocess.check_output(["git", "-C", str(repo), "-c", "user.name=Test",
                                            "-c", "user.email=test@example.invalid", "-c", "commit.gpgSign=false",
                                            "-c", "core.autocrlf=false", *args]).decode().strip()

        def commit(s):
            for name, raw in self.files(s).items():
                (repo/name).write_bytes(raw)
            run("add", "CITY.md", "state.json")
            run("commit", "-qm", "City • tick", "-m", "Engine-SHA: " + "b"*40)
            return run("rev-parse", "HEAD")

        run("init", "-q")
        start = commit(self.s)
        vault.backup(repo, folder, start, start=start)
        self.s["revision"] += 1
        middle = commit(self.s)
        final = self.settle()
        tip = commit(final)
        for _ in range(2):
            vault.backup(repo, folder, tip)
        self.assertEqual(vault.verified(folder)[1]["engine"], "b"*40)
        vault.restore(folder, middle, self.home/"offline")
        self.assertEqual(guard.read(self.home/"offline"), self.s)
        self.assertEqual(self.settle(), final)
        with self.assertRaises(ValueError):
            vault.restore(folder, middle, self.home/"offline")
        with self.assertRaises(ValueError):
            vault.backup(repo, folder, start)
        (folder/middle/"world"/"state.json").write_bytes(b"{}")
        with self.assertRaises(ValueError):
            vault.restore(folder, middle, self.home/"corrupt")
        self.assertFalse((self.home/"corrupt").exists())

    def test_workflow_uses_separate_writer_and_single_state_branch(self):
        flow = Path(__file__).with_name(".github").joinpath("workflows", "city.yml").read_text()
        calculate, writer = flow.split("\n  publish:\n")
        writer = writer.split("\n  updates:\n")[0]
        self.assertNotIn(": write", calculate)
        self.assertEqual(flow.count("contents: write"), 1)
        self.assertNotIn("python3 -I city.py", writer)
        self.assertIn("guard.py publish", writer)
        self.assertIn("HEAD:refs/heads/world-state", writer)
        self.assertNotIn("--force", writer)
