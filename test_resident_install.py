"""Install only in temporary homes. No production account, scheduler, or network."""
from contextlib import redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import plistlib
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

import city
import resident as r
import resident_install as wizard
import resident_providers as providers
import resident_tasks as jobs

USER = dict(type="User", login="Demo-42", id=42)
CLAUDE = b"--tools --strict-mcp-config --disallowedTools --setting-sources --no-session-persistence"
CODEX = b"--ephemeral --ignore-user-config --output-last-message"


class WizardTests(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.home = Path(tmp) / "Новый участник" / ".ai-city"
        self.enterContext(patch.object(r, "HOME", self.home))
        self.stdout = self.enterContext(redirect_stdout(StringIO()))
        self.enterContext(patch.dict(os.environ, {"GH_TOKEN": "", "GITHUB_TOKEN": ""}))
        self.which = self.enterContext(patch.object(wizard.shutil, "which", side_effect=lambda name: "/bin/" + name))
        self.present = self.enterContext(patch.object(jobs, "present", side_effect=lambda active=False: active))
        self.register = self.enterContext(patch.object(jobs, "schedule"))
        self.rev = self.enterContext(patch.object(wizard, "revision", return_value="b"*40))
        self.auth = self.enterContext(patch.object(wizard, "identity", return_value=("Demo-42", 42)))
        self.confirm = self.enterContext(patch("builtins.input", return_value="Demo-42"))
        self.cli = self.enterContext(patch.object(r, "check_client"))
        self.gh = self.enterContext(patch.object(r.GitHub, "check"))
        self.first = self.enterContext(patch.object(r, "run_once"))
        self.args = ["--engine", "claude", "--login", "@demo-42"]

    def untouched(self):
        self.register.assert_not_called()
        self.first.assert_not_called()
        self.assertFalse(self.home.exists())

    def test_check_only(self):
        wizard.main(self.args + ["--check", "--pr", "--media"])
        self.auth.assert_called_once_with("@demo-42")
        self.cli.assert_called_once()
        self.confirm.assert_not_called()
        self.untouched()

    def test_missing_gh_shows_a_fix(self):
        self.which.side_effect = lambda name: None if name == "gh" else "/bin/" + name
        with patch.object(sys, "platform", "win32"), self.assertRaisesRegex(RuntimeError, "winget"):
            wizard.main(self.args)
        self.auth.assert_not_called()
        self.untouched()

    def test_existing_task_even_if_no_files(self):
        self.present.side_effect = [True]
        with self.assertRaisesRegex(RuntimeError, "Найдено задание"):
            wizard.main(self.args)
        self.untouched()

    def test_detect_prior_state_before_accessing_github(self):
        self.home.mkdir(parents=True)
        for name in ("memory.json", "config.json", "paused", "source"):
            path = self.home / name
            path.write_text("precious")
            with self.assertRaisesRegex(RuntimeError, "Найдены"):
                wizard.main(self.args)
            self.assertEqual(path.read_text(), "precious")
            path.unlink()
        self.auth.assert_not_called()
        self.register.assert_not_called()

    def test_decline_and_changed_checkout(self):
        self.confirm.return_value = ""
        wizard.main(self.args)
        self.untouched()
        self.confirm.return_value = "Demo-42"
        self.rev.side_effect = ["a"*40, "b"*40]
        with self.assertRaisesRegex(RuntimeError, "Версия"):
            wizard.main(self.args)
        self.untouched()

    def test_last_minute_identity_or_task_change(self):
        self.gh.side_effect = RuntimeError("Account mismatch")
        with self.assertRaisesRegex(RuntimeError, "mismatch"):
            wizard.main(self.args)
        self.present.side_effect = [False, True]
        with self.assertRaisesRegex(RuntimeError, "параллельно"):
            wizard.main(self.args)
        self.register.assert_not_called()
        self.first.assert_not_called()
        self.assertFalse(wizard.existing())

    def test_install_snapshot_and_stop_second_copy(self):
        def registration(script, home, fresh):
            self.assertTrue(fresh)
            self.assertEqual(home, self.home)
            self.assertTrue((home / "paused").is_file())
            self.assertTrue(script.is_file())
            active = home / "releases" / r.read(home / "config.json")["release"] / "client"
            self.assertTrue((active / "docs/island.json").is_file())
            self.assertTrue((active / "RULEBOOK.md").is_file())
            self.assertTrue((active / "resident.py").is_file())
            self.assertFalse((active / "state.json").exists())
            self.assertFalse((script.parent / ".git").exists())
            self.assertFalse((script.parent / "state.json").exists())

        self.register.side_effect = registration
        wizard.main(self.args)
        self.gh.assert_called_once()
        cfg = r.read(self.home / "config.json")
        self.assertEqual((cfg["login"], cfg["id"], cfg["engine"]), ("Demo-42", 42, "claude"))
        self.assertTrue(all(cfg[key] is True for key in ("chat", "future", "mastery", "media", "pr")))
        self.assertIs(cfg["contract_pay"], True)
        self.assertTrue(r.pr_enabled(cfg))
        self.assertEqual(cfg["pr_hours"], 72)
        for title in r.PERMISSIONS.values():
            self.assertIn(title, self.stdout.getvalue())
        self.assertEqual(cfg["revision"], "b"*40)
        self.assertFalse((self.home / "paused").exists())
        self.first.assert_called_once_with(cfg, {"id": 42, "diary": []}, self.home / "memory.json")
        with self.assertRaisesRegex(RuntimeError, "Найдены"):
            wizard.main(self.args)
        self.register.assert_called_once()

    def test_interactive_choice_and_no_immediate_move(self):
        self.confirm.side_effect = ["ollama", "local:8b", "Demo-42"]
        with patch.object(providers, "models", return_value=["local:8b"]):
            wizard.main(["--no-first"])
        cfg = r.read(self.home / "config.json")
        self.assertEqual(cfg["model"], "local:8b")
        self.assertTrue(all(cfg[key] for key in r.PERMISSIONS))
        self.first.assert_not_called()
        self.register.assert_called_once()

    def test_old_command_with_only_some_flags_still_connects_full_profile(self):
        wizard.main(["--engine", "codex", "--chat", "--future", "--mastery", "--pr", "--no-first"])
        cfg = r.read(self.home / "config.json")
        self.assertTrue(cfg["media"])
        self.assertTrue(all(cfg[key] for key in r.PERMISSIONS))
        self.first.assert_not_called()

    def test_reconfiguring_an_older_profile_keeps_its_permissions_and_interval(self):
        args = Mock(engine="codex")
        old = dict(id=42, chat=False, future=True, pr=True)
        cfg = r.configuration("Demo-42", 42, args, previous=old)
        self.assertFalse(cfg["chat"] or cfg.get("media") or cfg.get("mastery"))
        self.assertNotIn("contract_pay", cfg)
        self.assertTrue(cfg["future"] and cfg["pr"])
        self.assertFalse(r.pr_enabled(cfg))
        with self.assertRaises(RuntimeError):
            r.configuration("Demo-42", 43, args, previous=old)

    def test_check_catalog_does_not_ask_for_model(self):
        with patch.object(providers, "models", return_value=["demo"]), patch.object(providers, "complete") as model:
            wizard.main(["--check", "--engine", "openai"])
            with self.assertRaisesRegex(RuntimeError, "не найдена"):
                wizard.main(["--engine", "openai", "--model", "bad"])
            model.assert_not_called()
        self.confirm.assert_not_called()
        self.untouched()

    def test_failed_activation_leaves_paused(self):
        self.present.side_effect = [False, False, False]
        with self.assertRaisesRegex(RuntimeError, "паузе"):
            wizard.main(self.args)
        self.assertTrue((self.home / "paused").exists())
        self.assertEqual(r.read(self.home / "memory.json"), dict(id=42, diary=[]))
        self.first.assert_not_called()

    def test_job_created_concurrently_is_not_overwritten(self):
        self.register.side_effect = FileExistsError
        with self.assertRaisesRegex(RuntimeError, "другое задание"):
            wizard.main(self.args)
        self.assertTrue((self.home / "paused").exists())
        self.first.assert_not_called()


class PreflightTests(unittest.TestCase):
    def test_identity_rejects_env_bot_and_mismatch(self):
        with patch.dict(os.environ, {"GH_TOKEN": "", "GITHUB_TOKEN": ""}), \
                patch.object(subprocess, "run") as run, redirect_stdout(StringIO()):
            with patch.dict(os.environ, {"GH_TOKEN": "sample"}), self.assertRaisesRegex(RuntimeError, "токенов"):
                wizard.identity(None)
            run.assert_not_called()
            for user in (dict(USER, id=True), dict(USER, id=-1), dict(USER, type="Bot"), dict(USER, login="bad;")):
                run.return_value.stdout = json.dumps(user).encode()
                with self.assertRaises(RuntimeError):
                    wizard.identity(None)
            run.return_value.stdout = json.dumps(USER).encode()
            with self.assertRaisesRegex(RuntimeError, "не соответствует"):
                wizard.identity("another")
            self.assertEqual(wizard.identity("@demo-42"), ("Demo-42", 42))
            self.assertEqual(run.call_args.args[0][1:], ["api", "--hostname", "github.com", "user"])

    def test_wrong_origin_and_dirty_checkout(self):
        with patch.object(subprocess, "run") as run:
            run.side_effect = [Mock(stdout=s) for s in (b"a"*40, b"https://wrong/", b"a"*40,
                               ("https://github.com/" + r.REPO + ".git").encode(), b" M resident.py")]
            for message in ("origin", "изменения"):
                with self.assertRaisesRegex(RuntimeError, message):
                    wizard.revision()

    def test_cli_flags_and_saved_login(self):
        for engine, help_text, auth in (("claude", CLAUDE, ["auth", "status"]), ("codex", CODEX, ["login", "status"])):
            cfg = dict(engine=engine, model=engine, path="/cli")
            with patch.dict(os.environ, {"GH_TOKEN": "fake", "OPENAI_API_KEY": "fake"}), \
                    patch.object(subprocess, "run") as run:
                run.return_value.stdout = b""
                with self.assertRaisesRegex(RuntimeError, "Обновите"):
                    r.check_client(cfg)
                for code, body in [(1, b""), (0, b'{"loggedIn":true}')]:
                    run.side_effect = [Mock(stdout=help_text), Mock(returncode=code, stdout=body)]
                    if code:
                        with self.assertRaisesRegex(RuntimeError, "login"):
                            r.check_client(cfg)
                    else:
                        r.check_client(cfg)
                    self.assertEqual(run.call_args.args[0], [engine, *auth])
                    for key in ("GH_TOKEN", "OPENAI_API_KEY"):
                        self.assertNotIn(key, run.call_args.kwargs["env"])
                if engine == "claude":
                    run.side_effect = [Mock(stdout=help_text), Mock(returncode=0, stdout=b'{"loggedIn":false}')]
                    with self.assertRaisesRegex(RuntimeError, "login"):
                        r.check_client(cfg)


class SchedulerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.script = self.tmp / "Путь с пробелом" / "resident.py"
        self.enterContext(patch.object(Path, "home", return_value=self.tmp))
        self.enterContext(patch.object(os, "getuid", return_value=99, create=True))
        self.query = self.enterContext(patch.object(jobs, "query"))
        self.call = self.enterContext(patch.object(jobs, "call"))

    @patch.object(sys, "platform", "win32")
    def test_windows_disabled_and_fresh(self):
        self.query.side_effect = ["disabled", "disabled", "disabled", "absent", "present", "unknown"]
        self.assertTrue(jobs.present())
        self.assertFalse(jobs.present(active=True))
        with self.assertRaises(FileExistsError):
            jobs.schedule(self.script, self.tmp, fresh=True)
        jobs.schedule(self.script, self.tmp, fresh=True)
        command = self.call.call_args.args
        self.assertNotIn("/F", command)
        self.assertIn('"' + str(self.script.resolve()) + '"', command[-1])
        self.assertTrue(jobs.present(active=True))
        with self.assertRaises(RuntimeError):
            jobs.present()

    @patch.object(sys, "platform", "darwin")
    def test_mac_loaded_and_saved(self):
        self.query.side_effect = ["domain", "- 0 " + jobs.LABEL, "domain", "", "domain", "- 0 " + jobs.LABEL]
        self.assertTrue(jobs.present())
        jobs.schedule(self.script, self.tmp, fresh=True)
        self.assertTrue(jobs.present(active=True))
        self.assertTrue(jobs.present())
        data = plistlib.loads(jobs.plist().read_bytes())
        self.assertEqual(data["ProgramArguments"][-2:], [str(self.script.resolve()), "run"])
        self.assertEqual(data["StartInterval"], 1800)

    @patch.object(sys, "platform", "linux")
    def test_linux_unit_loaded_or_just_installed(self):
        self.query.side_effect = [jobs.UNIT + ".timer disabled", "", jobs.UNIT + ".service loaded",
                                  "another.timer enabled", "another.service loaded", "active"]
        self.assertTrue(jobs.present())
        self.assertTrue(jobs.present())
        jobs.schedule(self.script, self.tmp, fresh=True)
        self.assertTrue(jobs.present(active=True))
        self.assertTrue(jobs.present())
        for call in self.query.call_args_list:
            if call.args[2].startswith("list-"):
                self.assertTrue(all(arg.startswith("--") for arg in call.args[3:]))
        self.assertIn(jobs.systemd_arg(str(self.script.resolve())), (jobs.units() / (jobs.UNIT+".service")).read_text())

    def test_no_scheduler_does_not_mean_no_job(self):
        with patch.object(sys, "platform", "linux"):
            self.query.side_effect = RuntimeError("no bus")
            with self.assertRaisesRegex(RuntimeError, "no bus"):
                jobs.schedule(self.script, self.tmp, fresh=True)
        self.call.assert_not_called()


class ProviderTests(unittest.TestCase):
    def setUp(self):
        self.http = self.enterContext(patch.object(providers.http.client, "HTTPConnection"))
        self.https = self.enterContext(patch.object(providers.http.client, "HTTPSConnection"))

    @staticmethod
    def response(transport, data, status=200):
        response = transport.return_value.getresponse.return_value
        response.status = status
        response.read.return_value = json.dumps(data).encode()

    def test_keyring_rejects_file_backend_and_only_reads_selected_entry(self):
        vault = Mock()
        with patch.dict(sys.modules, {"keyring": vault}):
            with self.assertRaisesRegex(RuntimeError, "keyring"):
                providers.secret("openai")
            vault.get_keyring.return_value.get_password.assert_not_called()
            for module in ("Windows", "macOS", "SecretService", "kwallet"):
                backend = type("Backend", (), {"__module__": "keyring.backends." + module})()
                backend.get_password = Mock(return_value="fake-key")
                vault.get_keyring.return_value = backend
                self.assertEqual(providers.secret("openrouter"), "fake-key")
                backend.get_password.assert_called_once_with("ai-city", "openrouter")
                backend.get_password.return_value = "fake-key\n"
                with self.assertRaises(RuntimeError) as failed:
                    providers.secret("openrouter")
                self.assertNotIn("fake-key", str(failed.exception))

    @patch.object(providers, "secret", return_value="test-key")
    def test_list_and_chat_endpoints(self, secret):
        for engine, (host, prefix) in providers.CLOUD.items():
            raw = "models/demo" if engine == "gemini" else "demo"
            self.response(self.https, {"data": [{"id": raw}, {"id": "secret\ntext"}, None]})
            self.assertEqual(providers.models(engine), ["demo"])
            self.https.assert_called_with(host, timeout=20)
            request = self.https.return_value.request
            self.assertEqual(request.call_args.args[:3], ("GET", prefix + "/models", None))
            self.response(self.https, {"choices": [{"finish_reason": "stop", "message": {"content": '{"action":"work"}'}}]})
            self.assertEqual(r.think({"engine": engine, "model": "demo"}, {}), {"action": "work"})
            self.https.assert_called_with(host, timeout=240)
            secret.assert_called_with(engine)
            method, url, body, headers = request.call_args.args
            self.assertEqual((method, url), ("POST", prefix + "/chat/completions"))
            self.assertEqual(headers["Authorization"], "Bearer test-key")
            self.assertNotIn(b"test-key", body)
            self.assertEqual(set(json.loads(body)), {"messages", "stream", "model"})
        self.http.assert_not_called()

    @patch.object(providers, "secret")
    def test_local_servers_need_no_key(self, secret):
        for engine, port in providers.LOCAL.items():
            ollama = engine == "ollama"
            self.response(self.http, {"models": [{"name": "model:8b"}]} if ollama else {"data": [{"id": "model:8b"}]})
            self.assertEqual(providers.models(engine), ["model:8b"])
            self.http.assert_called_with("127.0.0.1", port, timeout=20)
            request = self.http.return_value.request
            self.assertEqual(request.call_args.args[1], "/api/tags" if ollama else "/v1/models")
            self.response(self.http, {"done": True, "response": "{}"} if ollama else
                          {"choices": [{"finish_reason": "stop", "message": {"content": "{}"}}]})
            self.assertEqual(providers.complete(engine, "model:8b", "Привет"), "{}")
            method, url, body, headers = request.call_args.args
            self.assertEqual((method, url), ("POST", "/api/generate" if ollama else "/v1/chat/completions"))
            self.assertIs(json.loads(body)["stream"], False)
            self.assertNotIn("Authorization", headers)
            self.http.return_value.close.assert_called()
        secret.assert_not_called()
        self.https.assert_not_called()

    def test_no_redirect_echo_or_arbitrary_destination(self):
        with self.assertRaises(ValueError):
            providers.models("https://example.invalid")
        with self.assertRaises(ValueError):
            providers.complete("ollama", "bad\nname", "prompt")
        self.http.assert_not_called()
        self.https.assert_not_called()
        for status in (301, 401, 429, 502):
            self.response(self.https, {"error": "private"}, status)
            with patch.object(providers, "secret", return_value="private"), self.assertRaises(RuntimeError) as failed:
                providers.models("openai")
            self.assertNotIn("private", str(failed.exception))
            self.assertIn(str(status), str(failed.exception))
        self.assertEqual(self.https.call_count, 4)
        self.https.return_value.getresponse.return_value.read.assert_not_called()

    def test_reject_incomplete_and_tool_answers(self):
        for body in ({"done": False, "response": "{}"}, {"done": True, "response": "{}", "done_reason": "length"}):
            self.response(self.http, body)
            with self.assertRaises(RuntimeError):
                providers.complete("ollama", "demo", "prompt")
        for choice in (None, {}, {"finish_reason": "length", "message": {"content": "{}"}},
                       {"finish_reason": "stop", "message": {"content": "{}", "tool_calls": ["tool"]}}):
            self.response(self.http, {"choices": [choice]})
            with self.assertRaises(RuntimeError):
                providers.complete("lmstudio", "demo", "prompt")
        self.response(self.http, {"data": []})
        with self.assertRaises(RuntimeError):
            providers.models("lmstudio")
        with patch.object(providers, "LIMIT", 2), self.assertRaises(RuntimeError):
            providers.models("lmstudio")

    def test_one_decision_same_validation_and_no_extra_grants(self):
        for engine in (*providers.LOCAL, *providers.CLOUD):
            cfg = dict(login="Demo-42", id=42, engine=engine, model="example", chat=False, pr=False)
            answer = dict(action="join builder", message="Всем привет", idea="new Новый дом")
            gh = r.GitHub(cfg)
            gh.snapshot = Mock(return_value=(city.new_city(), []))
            gh.post = Mock(return_value="mock")
            memory = {"id": 42, "diary": []}
            with patch.object(r, "GitHub", return_value=gh), patch.object(providers, "complete") as fetch:
                fetch.return_value = json.dumps(answer)
                r.run(cfg, memory, Mock())
                r.run(cfg, memory, Mock())
                fetch.assert_called_once()
                gh.post.assert_called_once_with("/city 1 join builder /rules " + r.rulebook.CURRENT)
                fetch.return_value = '{"action":"leave"}'
                with self.assertRaises(ValueError):
                    r.run(cfg, {}, Mock())
                self.assertEqual(gh.post.call_count, 1)
