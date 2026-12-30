"""Exercise upgrades and rollback in temporary profiles with a fake GitHub API."""
import base64
from contextlib import redirect_stdout
import hashlib
import os
from io import StringIO
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

import resident as r
import resident_install as wizard
import resident_loader as loader
import resident_update as updates
import rulebook
from test_resident import CFG


class UpdatesTest(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve() / "Житель" / ".ai-city"
        self.enterContext(patch.object(r, "HOME", self.home))
        self.enterContext(patch.object(loader, "HOME", self.home))
        self.enterContext(redirect_stdout(StringIO()))
        self.source = self.home / "source"
        self.source.mkdir(parents=True)
        self.old = self.source / "resident.py"
        self.old.write_bytes(b"# previous client\n")
        self.config = self.home / "config.json"
        self.journal = self.home / "memory.json"
        self.paused = self.home / "paused"
        self.paused.touch()
        r.write(self.config, dict(CFG, pr_hours=144, chat=False, revision="1"*40))
        r.write(self.journal, dict(id=42, rules_id="old", diary=[dict(character="Маэстро", goal="Музей")],
                                   attempt=11, next_pr_at="2030-01-01T00:00:00Z"))
        self.memory = self.journal.read_bytes()
        self.identity = self.enterContext(patch.object(wizard, "identity", return_value=(CFG["login"], 42)))
        self.sha = "a" * 40
        self.head = "b" * 40
        self.enterContext(patch.object(wizard, "revision", return_value=self.sha))
        self.enterContext(patch.object(wizard.tasks, "present", return_value=True))
        self.schedule = self.enterContext(patch.object(wizard.tasks, "schedule"))
        self.first = self.enterContext(patch.object(r, "run_once"))
        self.confirm = self.enterContext(patch("builtins.input", return_value=CFG["login"]))
        self.gh = self.enterContext(patch.object(r, "GitHub")).return_value
        self.branch = dict(protected=True, commit=dict(sha=self.sha, commit=dict(verification=dict(verified=True))))
        self.pr = dict(merged_at="now", merge_commit_sha=self.sha, head=dict(sha=self.head),
                       base=dict(ref="master", repo=dict(full_name=r.REPO)))
        self.check = dict(name="verify", app=dict(slug="github-actions"), conclusion="success", head_sha=self.head)
        self.tree = []
        self.responses = {"/branches/master": self.branch, f"/commits/{self.sha}/pulls": [self.pr],
                          f"/commits/{self.head}/check-runs?check_name=verify": dict(check_runs=[self.check]),
                          f"/git/trees/{self.sha}?recursive=1": dict(tree=self.tree, truncated=False)}
        self.gh.api.side_effect = lambda path: self.responses[path.removeprefix(r.API)]
        self.rules = dict(id=rulebook.CURRENT, client=rulebook.CLIENT)

    def fake_download(self):
        for name in rulebook.files(rulebook.ROOT):
            data = (rulebook.ROOT / name).read_bytes()
            oid = hashlib.sha1(f"blob {len(data)}\0".encode() + data, usedforsecurity=False).hexdigest()
            self.responses["/git/blobs/" + oid] = dict(content=base64.b64encode(data).decode())
            self.tree.append(dict(path=name, type="blob", mode="100644", sha=oid, size=len(data)))
        for name in ("../config.json", "professions/../x.json", "other.py", "source/resident.py", "state.json"):
            self.tree.append(dict(path=name, type="blob", mode="100644", sha="c"*40, size=1))

    def assert_private(self):
        self.assertEqual(self.memory, self.journal.read_bytes())
        self.assertTrue(self.paused.exists())
        self.schedule.assert_not_called()
        self.first.assert_not_called()
        self.gh.post.assert_not_called()
        cfg = r.read(self.config)
        self.assertEqual(cfg["pr_hours"], 144)
        self.assertFalse(cfg["chat"])
        self.assertNotIn("media", cfg)
        self.assertNotIn("future", cfg)

    def test_upgrade_old_checkout_duplicate_and_rollback_offline(self):
        (self.source / ".git").mkdir()
        wizard.main(["--upgrade"])
        self.assertEqual((self.source / "resident_original.py").read_bytes(), b"# previous client\n")
        self.assertTrue((self.source / ".git").is_dir())
        first = self.config.read_bytes()
        self.assertTrue(r.read(self.config)["verified_updates"])
        self.assertEqual(loader.entry().read_bytes(), (rulebook.ROOT / "resident.py").read_bytes())
        wizard.main(["--upgrade"])
        self.assertEqual(self.config.read_bytes(), first)
        self.identity.reset_mock()
        wizard.main(["--rollback"])
        self.identity.assert_not_called()
        self.assertEqual(loader.entry().read_bytes(), b"# previous client\n")
        self.assertFalse(r.read(self.config)["verified_updates"])
        with self.assertRaises(RuntimeError):
            wizard.main(["--rollback"])
        self.assert_private()

    def test_cancel_or_wrong_account_never_converts_the_source(self):
        before = self.config.read_bytes()
        self.confirm.return_value = ""
        wizard.main(["--upgrade"])
        self.identity.return_value = (CFG["login"], 999)
        with self.assertRaises(RuntimeError):
            wizard.main(["--upgrade"])
        with self.assertRaises(RuntimeError):
            wizard.main(["--upgrade", "--login", "Other"])
        self.assertEqual(before, self.config.read_bytes())
        self.assertEqual(self.old.read_bytes(), b"# previous client\n")
        self.assert_private()

    def test_only_signed_protected_merged_and_green(self):
        self.assertEqual(updates.verified_master(self.gh), self.sha)
        for target, field, value in [(self.branch, "protected", False),
                                     (self.branch["commit"]["commit"]["verification"], "verified", False),
                                     (self.pr, "merged_at", None), (self.pr, "merge_commit_sha", self.head),
                                     (self.pr["base"], "ref", "dev"), (self.check, "head_sha", self.sha),
                                     (self.check["app"], "slug", "other"), (self.check, "conclusion", "failure")]:
            with self.subTest(field=field), patch.dict(target, {field: value}), self.assertRaises(RuntimeError):
                updates.verified_master(self.gh)
        self.assertFalse((self.home / "releases").exists())

    def test_verified_update_smoke_and_rollback(self):
        wizard.main(["--upgrade"])
        original = loader.entry()
        self.fake_download()
        cfg = r.read(self.config)
        saved = lambda value: r.write(self.config, value)
        result = updates.update(self.gh, self.home, cfg, self.rules, saved)
        self.assertEqual(result, updates.RESTART)
        path = loader.entry()
        self.assertNotEqual(path, original)
        self.assertTrue(original.exists())
        self.assertEqual(rulebook.client_digest(path.parent), rulebook.CLIENT)
        self.assertEqual({p.relative_to(path.parent).as_posix() for p in path.parent.rglob("*") if p.is_file()},
                         set(rulebook.files(rulebook.ROOT)))
        status = subprocess.run([sys.executable, "-I", "-X", "utf8", "-B", str(self.old), "status"],
                                env={**{k: os.environ[k] for k in ("SystemRoot", "WINDIR") if k in os.environ},
                                     "HOME": str(self.home.parent), "USERPROFILE": str(self.home.parent)},
                                check=True, capture_output=True, timeout=10)
        self.assertIn(CFG["login"].encode(), status.stdout)
        wizard.main(["--rollback"])
        self.assertEqual(loader.entry(), original)
        self.assert_private()

    def test_bad_link_hash_edition_or_smoke_never_switches(self):
        self.fake_download()
        first = self.tree[0]
        blob = self.responses["/git/blobs/" + first["sha"]]
        before = self.config.read_bytes()
        for target, field, value in [(first, "mode", "120000"), (blob, "content", "AAAA"),
                                     (self.rules, "id", "13.1-0000000000000000"),
                                     (self.rules, "client", "1"*64)]:
            with self.subTest(field=field), patch.dict(target, {field: value}), \
                    patch.object(updates.subprocess, "run") as smoke, self.assertRaises(RuntimeError):
                updates.update(self.gh, self.home, CFG, self.rules, self.fail)
            smoke.assert_not_called()
        with patch.object(updates.subprocess, "run", side_effect=OSError), self.assertRaises(OSError):
            updates.update(self.gh, self.home, CFG, self.rules, self.fail)
        self.assertEqual(self.config.read_bytes(), before)
        self.assertFalse((self.home / "releases").exists())
        self.assert_private()

    def test_failed_config_write_preserves_old_client(self):
        wizard.main(["--upgrade"])
        before = self.config.read_bytes()
        old = loader.entry()
        self.fake_download()
        with self.assertRaises(OSError):
            updates.update(self.gh, self.home, r.read(self.config), self.rules, Mock(side_effect=OSError))
        self.assertEqual(self.config.read_bytes(), before)
        self.assertEqual(loader.entry(), old)
        self.assertEqual(len(list((self.home / "releases").iterdir())), 1)
        self.assert_private()

    def test_release_path_cannot_escape(self):
        r.write(self.config, dict(CFG, release="../../other"))
        with self.assertRaises(SystemExit):
            loader.entry()

    def test_manifest_accepts_new_game_modules_but_not_external_paths(self):
        stage = self.home / "stage"
        stage.mkdir()
        modules = ["resident", "resident_update", "city", "rulebook"]
        for name in ("../run", "/etc/test", r"..\config", "stage.py", "resident"):
            r.write(stage / "client.json", dict(modules=modules + [name]))
            with self.assertRaises(ValueError):
                list(rulebook.files(stage))
        r.write(stage / "client.json", dict(modules=modules + ["new_game"]))
        self.assertIn("new_game.py", list(rulebook.files(stage)))
