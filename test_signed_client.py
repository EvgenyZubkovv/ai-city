"""Real ephemeral OpenSSH signatures. No account, release upload, scheduler or HTTP."""
import contextlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import resident
import resident_install as wizard
import resident_loader as loader
import resident_update as updates
import rulebook
from security import client_trust as trust


class SignedClientTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.root = Path(cls.tmp.name).resolve()
        cls.key = cls.root/"release"
        trust.run("ssh-keygen", "-q", "-t", "ed25519", "-f", str(cls.key), "-N", "")
        cls.repo = cls.root/"package"
        cls.repo.mkdir()
        for name in set(rulebook.files(rulebook.ROOT)) | trust.EXTRA:
            path = cls.repo/name
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(rulebook.ROOT/name, path)

        def git(*args):
            return trust.run("git", "-c", "core.autocrlf=false", "-c", "user.name=Test",
                             "-c", "user.email=demo@example.invalid", "-c", "commit.gpgSign=false",
                             *args, cwd=cls.repo)
        git("init", "-q")
        git("add", ".")
        git("commit", "-qm", "release")
        cls.sha = git("rev-parse", "HEAD").decode().strip()
        cls.policy = trust.manifest(cls.repo, cls.sha, 1, [], False, 7)
        cls.envelope = trust.sign(cls.policy, cls.key)

    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        shutil.copyfile(self.key.with_suffix(".pub"), self.home/"release.pub")
        self.network = self.enterContext(patch.object(trust, "api"))
        self.network.side_effect = AssertionError("Unexpected GitHub request")

    def release(self, env):
        self.network.side_effect = None
        self.network.return_value = dict(draft=False, prerelease=False, body='```json\n'+json.dumps(env)+'\n```')
        return trust.channel(self.home)

    def test_signature_pin_and_rejection_before_execution(self):
        p = self.release(self.envelope)
        self.assertEqual(p, self.policy)
        with patch.object(trust, "provenance") as proof, self.assertRaises(RuntimeError):
            trust.allowed(p, "b"*40)
        proof.assert_not_called()
        for invalid in [dict(p, repo="someone/other"), dict(p, sha="a"*40), dict(p, files={})]:
            with self.assertRaises(subprocess.CalledProcessError):
                self.release(dict(self.envelope, policy=invalid))
        expired = trust.sign(dict(p, expires=1), self.key)
        with self.assertRaises(RuntimeError):
            self.release(expired)
        pause = self.release(trust.sign(dict(p, serial=2, paused=True, revoked=[self.sha]), self.key))
        with self.assertRaises(RuntimeError):
            trust.allowed(pause, self.sha)
        for replay in (self.envelope, trust.sign(dict(p, serial=3), self.key)):
            with self.assertRaises(RuntimeError):
                self.release(replay)
        with self.assertRaises(RuntimeError):
            trust.allowed(dict(p, paused=True), self.sha)

    def test_provenance(self):
        sha, head = self.sha, "2"*40
        check = dict(head_sha=head, app=dict(slug="github-actions"), name="verify", conclusion="success")
        data = {"/branches/master": dict(protected=True, commit=dict(sha=sha)),
                "/commits/"+sha: dict(sha=sha, commit=dict(verification=dict(verified=True))),
                "/commits/"+sha+"/pulls": [dict(head=dict(sha=head), merged_at="today", merge_commit_sha=sha,
                                                 base=dict(ref="master", repo=dict(full_name=trust.REPO)))],
                "/commits/"+head+"/check-runs?check_name=verify": dict(check_runs=[check])}
        self.network.side_effect = data.__getitem__
        trust.provenance(sha)
        with patch.dict(check, conclusion="failure"), self.assertRaises(RuntimeError):
            trust.provenance(sha)
        with patch.dict(data["/branches/master"], protected=False), self.assertRaises(RuntimeError):
            trust.provenance(sha)

    def test_download_only_exact_files_without_checkout(self):
        real = trust.run

        def local(*cmd, **kwargs):
            if cmd[:2] == ("git", "fetch"):
                cmd = [*cmd[:-2], str(self.repo), cmd[-1]]
            return real(*cmd, **kwargs)
        with patch.object(trust, "run", side_effect=local), patch.object(trust, "provenance"):
            root = trust.fetch(self.policy, self.home)
            trust.verify_files(root, self.policy["files"])
            (root/"resident.py").write_text("changed")
            with self.assertRaises(RuntimeError):
                trust.verify_files(root, self.policy["files"])
            with self.assertRaises(RuntimeError):
                trust.fetch(dict(self.policy, files={}), self.home/"other")
            self.assertFalse((self.home/"other"/"verified").exists())

    def test_offline_pause_and_status_do_not_start_a_version(self):
        self.enterContext(patch.object(loader, "HOME", self.home))
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        (self.home/"memory.json").write_bytes(b"{}")
        cfg = {"login": "Example", "id": 13, "revision": self.sha, "approved_files": {}}
        (self.home/"config.json").write_text(json.dumps(cfg))
        with patch.object(loader, "entry", side_effect=AssertionError), patch.object(loader.subprocess, "call") as call:
            self.assertEqual(loader.main(["status"]), 0)
            self.assertEqual(loader.main(["pause"]), 0)
            self.assertEqual(loader.main(["run"]), 0)
            call.assert_not_called()
            self.assertTrue((self.home/"paused").is_file())
            with patch.object(loader.Path, "home", return_value=self.home), self.assertRaises(SystemExit):
                loader.main(["preview"])

    def test_smoke_home_is_disposable_and_legacy_download_is_blocked(self):
        with patch.object(updates.subprocess, "run") as run:
            updates.check(self.repo, rulebook.CLIENT, rulebook.CURRENT)
        env = run.call_args.kwargs["env"]
        self.assertEqual(env["HOME"], env["USERPROFILE"])
        self.assertFalse(Path(env["HOME"]).exists())
        self.assertFalse(set(env) - {"HOME", "USERPROFILE", "SystemRoot", "WINDIR"})
        with patch.object(updates, "verified_master") as remote:
            with self.assertRaises(RuntimeError):
                updates.update(None, self.home, {"approved_files": {}}, {}, self.fail)
            with self.assertRaises(RuntimeError):
                resident.upgrade_client(None, {"verified_updates": True}, {})
            remote.assert_not_called()

    def test_signed_consent_upgrade_revoke_and_rollback(self):
        h = self.home/".ai-city"
        h.mkdir()
        source = h/"source"
        source.mkdir()
        (source/"resident.py").write_bytes(b"# previous")
        journal, config = h/"memory.json", h/"config.json"
        journal.write_bytes(b'{"id":42,"diary":[]}')
        config.write_bytes(b'{"login":"Test","id":42,"verified_updates":true,"chat":false,"path":"test"}')
        for instance in (resident, loader, trust):
            self.enterContext(patch.object(instance, "HOME", h))
        self.enterContext(patch.object(wizard.tasks, "present", return_value=True))
        self.enterContext(patch.object(wizard, "identity", return_value=("Test",42)))
        self.enterContext(patch.object(resident, "GitHub"))
        self.enterContext(patch("builtins.input", return_value="Test"))
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        self.enterContext(patch.object(wizard, "ROOT", self.repo))
        no_task = self.enterContext(patch.object(wizard.tasks, "schedule"))
        no_move = self.enterContext(patch.object(resident, "run_once"))
        (h/"paused").touch()
        wizard.main(["--upgrade"], approved=self.policy)
        cfg = resident.read(config)
        self.assertFalse(cfg["verified_updates"] or cfg["signed_updates"])
        trust.check_active(cfg, self.policy)
        with self.assertRaises(RuntimeError):
            trust.check_active(dict(cfg, approved_files={}), self.policy)
        self.enterContext(patch.object(trust, "TRUST", self.home))
        newer = dict(self.policy, sha="c"*40, serial=2)
        with self.assertRaises(RuntimeError):
            trust.check_active(cfg, newer)
        self.release(self.envelope)
        trust.check_active(cfg, newer)
        with self.assertRaises(RuntimeError):
            wizard.main(["--upgrade","--auto-update"], approved=self.policy, automatic=True)
        wizard.main(["--upgrade", "--auto-update"], approved=self.policy)
        next_release = dict(self.policy, sha="c"*40, serial=2)
        wizard.main(["--upgrade","--auto-update"], approved=next_release, automatic=True)
        self.assertTrue(resident.read(config)["signed_updates"])
        with self.assertRaises(RuntimeError):
            wizard.main(["--rollback"], approved=dict(next_release, revoked=[self.sha]))
        wizard.main(["--rollback"], approved=next_release)
        self.assertEqual(resident.read(config)["revision"], self.sha)
        self.assertFalse(resident.read(config)["signed_updates"] or resident.read(config)["chat"])
        self.assertEqual(journal.read_bytes(), b'{"id":42,"diary":[]}')
        self.assertTrue((h/"paused").exists())
        with self.assertRaises(RuntimeError):
            trust.check_active(cfg, dict(next_release, revoked=[self.sha]))
        no_task.assert_not_called()
        no_move.assert_not_called()
