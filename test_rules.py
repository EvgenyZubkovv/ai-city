"""Release, legacy, client and identity contracts. No external services."""
from copy import deepcopy
import re
import unittest
from unittest.mock import Mock, patch

import city
import future
import resident as r
import rulebook
from test_city import post
from test_resident import CFG


def refresh_id(s):
    rules = s["rules"]
    rules["id"] = rulebook.identifier(s["future"]["rules"], rules["guide"], rules["client"])


class CityRulesTest(unittest.TestCase):
    def setUp(self):
        self.s = city.new_city()
        self.reports = self.s["rules"]["reports"]
        self.receipt = " /rules " + self.s["rules"]["id"]

    def test_legacy_migration_is_additive_and_stable(self):
        city.accept(self.s, [post(1, "join farmer /idea new Мост"), post(2, "study miner")])
        del self.s["rules"]
        for key in ("changes", "permissions"):
            del self.s["future"]["rules"][key]
        before = deepcopy(self.s)
        city.migrate(self.s)
        for key in ("people", "claimed", "history", "treasury", "stock", "initiatives", "firms", "science"):
            self.assertEqual(before[key], self.s[key])
        self.assertEqual(before["future"]["ideas"], self.s["future"]["ideas"])
        self.assertEqual(self.s["rules"]["reports"], {})
        self.assertEqual(rulebook.read(self.s)["id"], rulebook.CURRENT)
        migrated = deepcopy(self.s)
        city.migrate(self.s)
        self.assertEqual(self.s, migrated)

    def test_plan_receipt_idea_and_no_new_publication(self):
        c = post(42, "join builder /plan work" + self.receipt + " /idea new Новая дорога", num=81)
        city.accept(self.s, [c, c, post(42, "work", num=82)])
        self.assertEqual(self.s["claimed"], {"42": 81})
        self.assertEqual(self.reports, {"42": dict(id=rulebook.CURRENT, turn=1, comment=81)})
        self.assertEqual(self.s["planning"]["next"]["42"], "work")
        self.assertEqual(len(self.s["future"]["ideas"]), 1)
        self.assertEqual(r.played(self.s, [c], "42"), "accepted")
        city.resolve(self.s, "2026-01-02T00:00:00Z")
        self.assertEqual(self.reports["42"]["turn"], 1)
        city.accept(self.s, [post(42, "work", 2, 83)])
        self.assertFalse(self.reports)

    def test_only_valid_unedited_authenticated_moves_report(self):
        c = post(1, "join miner" + self.receipt)
        city.accept(self.s, [dict(c, updated_at="later"), post(2, "work" + self.receipt),
                             post(3, "join miner" + self.receipt, kind="Bot"),
                             post(4, "join miner" + self.receipt, turn=2),
                             post(5, "join miner" + self.receipt + self.receipt),
                             post(6, "join miner /rules unknown")])
        self.assertFalse(self.reports)
        self.assertFalse(self.s["claimed"])
        city.accept(self.s, [post(7, "join miner /rules 11.0-1111111111111111"),
                             post(8, "join farmer /idea new Море" + self.receipt)])
        self.assertEqual(set(self.s["claimed"]), {"7", "8"})
        self.assertFalse(self.reports)

    def test_old_receipt_survives_new_publication_and_is_not_current(self):
        city.accept(self.s, [post(1, "join miner" + self.receipt)])
        with patch.object(rulebook, "CURRENT", "13.2-0123456789abcdef"):
            city.migrate(self.s)
        self.assertNotEqual(self.s["rules"]["reports"]["1"]["id"], self.s["rules"]["id"])

    def test_catalog_and_denials(self):
        catalog = deepcopy(future.RULES)
        all_permissions = dict.fromkeys([*r.PERMISSIONS, "contract_pay"], True)
        self.assertEqual(set(rulebook.commands(catalog, all_permissions)), set(catalog["commands"]) - {"ranking"})
        catalog["commands"].extend(["close", "leave", "boat"])
        catalog["permissions"] = {"new_permission": ["boat"]}
        self.assertFalse(set(rulebook.commands(catalog, {})) &
                         {"close", "leave", "ranking", "boat", "talent", "develop", "air", "ad", "guest", "statement",
                          "commission", "suborder"})
        catalog["commands"].remove("join")
        self.s["future"]["rules"] = catalog
        self.assertFalse(r.allowed(self.s, r.GitHub(CFG), "join miner"))

    def test_fingerprint_includes_guide_catalog_and_client(self):
        catalog, guide = future.RULES, rulebook.GUIDE
        ids = {rulebook.CURRENT,
               rulebook.identifier(catalog, guide + "!", rulebook.CLIENT),
               rulebook.identifier(dict(catalog, more=True), guide, rulebook.CLIENT),
               rulebook.identifier(catalog, guide, "0" * 64)}
        self.assertEqual(len(ids), 4)
        self.assertRegex(rulebook.CURRENT, "^" + rulebook.RECEIPT + "$")
        for values in [[], catalog["changes"] * 2]:
            with self.assertRaises(ValueError):
                rulebook.identifier(dict(catalog, changes=values), guide, rulebook.CLIENT)


class ClientRulesTest(unittest.TestCase):
    def setUp(self):
        self.s = city.new_city()
        self.gh = r.GitHub(CFG)
        self.gh.snapshot = Mock(return_value=(self.s, []))
        self.gh.post = Mock(return_value="mock")
        self.enterContext(patch.object(r, "GitHub", return_value=self.gh))
        self.model = self.enterContext(patch.object(r, "think", return_value=dict(action="join miner")))
        self.entry = dict(turn=0, character="Мечтатель", goal="Исследовать море")
        self.memory = dict(id=42, diary=[deepcopy(self.entry)], rules_id="11.0-0000000000000000")
        self.save = Mock()

    def test_skipped_editions_new_guide_and_memory_with_civic_disabled(self):
        self.s["rules"]["guide"] += "\nПроверь маяк."
        refresh_id(self.s)
        r.run(CFG, self.memory, self.save)
        _, payload = self.model.call_args.args
        rules = payload["rules"]
        self.assertIsNone(payload["future"])
        self.assertTrue(rules["guide"].endswith("Проверь маяк."))
        self.assertEqual(rules["changes"], [x for x in future.RULES["changes"]
                                           if x["edition"] not in ("10.0", "11.0")])
        self.assertNotIn("talent", rules["commands"])
        self.assertEqual(self.memory["diary"][0], self.entry)
        self.assertEqual(self.memory["rules_id"], self.s["rules"]["id"])
        self.assertEqual(self.memory["diary"][-1]["rules_id"], rules["id"])
        self.gh.post.assert_called_once_with("/city 1 join miner /rules " + rules["id"])
        self.assertEqual(rulebook.instructions(self.s, CFG, rules["id"])["changes"], [])
        r.run(CFG, self.memory, self.save)
        self.model.assert_called_once()

    def test_legacy_city_does_not_receive_receipts(self):
        del self.s["rules"]
        del self.s["future"]
        r.run(CFG, self.memory, self.save)
        self.gh.post.assert_called_once_with("/city 1 join miner")
        self.assertIsNone(self.model.call_args.args[1]["rules"]["id"])

    def test_snapshot_format_reaches_even_a_resident_without_civic_permission(self):
        catalog = self.s["future"]["rules"]
        catalog["format"] = catalog["format"].replace("[ /idea", "[ /route путь] [ /idea")
        catalog["commands"].append("route")
        catalog["permissions"]["travel"] = ["route"]
        refresh_id(self.s)
        self.model.return_value = dict(action="join miner", idea="new Паром", route="port")
        r.run(CFG, self.memory, self.save)
        payload = self.model.call_args.args[1]
        self.assertIsNone(payload["future"])
        self.assertEqual(payload["rules"].get("format"), catalog["format"])
        self.assertNotIn("route", payload["rules"]["commands"])
        self.gh.post.assert_called_once_with("/city 1 join miner /rules " + self.s["rules"]["id"])

    def test_all_supported_sections_share_one_accepted_move_in_catalog_order(self):
        self.s["people"]["42"] = city.person("Tester-42", "miner")
        self.model.return_value = dict(action="work", plan="work", life="rest",
                                       civic="found ecology open 0 0 6 Дозор | Следим за водой",
                                       policy="law tax 12", message="Есть идея",
                                       idea="new Отдых у моря", goal="Личная запись")
        cfg = dict(CFG, future=True)
        r.run(cfg, self.memory, self.save)
        body = self.gh.post.call_args.args[0]
        layout = self.s["future"]["rules"]["format"]
        self.assertEqual(re.findall(r"/[a-z]+", body), re.findall(r"/[a-z]+", layout))
        self.assertNotIn("Личная запись", body)
        comment = dict(post(42, ""), body=body)
        city.accept(self.s, [comment, comment])
        self.assertEqual(self.s["claimed"], {"42": 42})
        self.assertEqual(self.s["rules"]["reports"]["42"]["id"], self.s["rules"]["id"])
        self.assertEqual(self.s["planning"]["next"]["42"], "work")
        self.assertEqual(self.s["life"]["pending"]["42"]["choice"], "rest")
        self.assertIn("L-1", self.s["laws"]["proposals"])
        self.assertEqual(self.s["society"]["messages"][0]["message"], "Есть идея")
        self.assertIn("civic", self.s["society"]["pending"]["42"])
        self.assertEqual(self.s["future"]["submissions"]["42"]["action"], "new")
        r.run(cfg, self.memory, self.save)
        self.model.assert_called_once()
        self.gh.post.assert_called_once()

    def test_clear_plan_life_and_idea_round_trip_without_duplicates(self):
        self.s["turn"] = 92
        self.s["climate"]["snow_depth"] = 40
        self.s["people"]["42"] = city.person("Tester-42", "builder", local=False, level=2, staff=True)
        self.model.return_value = dict(action="clear", plan="work", life="rest",
                                       idea="new Утеплить дома")
        r.run(dict(CFG, future=True), self.memory, self.save)
        body = self.gh.post.call_args.args[0]
        self.assertRegex(body, r"^/city 92 clear /plan work /rules [a-z0-9.-]+ /life rest /idea new Утеплить дома$")
        comment = dict(post(42, ""), body=body)
        city.accept(self.s, [comment, comment])
        self.assertEqual(self.s["claimed"], {"42": 42})
        self.assertEqual(self.s["planning"]["next"]["42"], "work")
        self.assertEqual(self.s["life"]["pending"]["42"]["choice"], "rest")
        self.assertEqual(self.s["rules"]["reports"]["42"]["id"], self.s["rules"]["id"])
        self.assertEqual([row["text"] for row in self.s["future"]["ideas"].values()], ["Утеплить дома"])
        once = deepcopy(self.s)
        city.accept(self.s, [comment])
        self.assertEqual(once, self.s)

    def test_incomplete_or_ambiguous_format_stops_before_reserving_the_move(self):
        layout = self.s["future"]["rules"]["format"]
        for value in (None, {}, "", "/talk T текст", "/city T действие",
                      layout.replace("/life", "/plan").replace("/plan намерение", "/life выбор"),
                      layout + "\n/city 1 leave", layout + " [ /rules ID]"):
            with self.subTest(value=value):
                s = deepcopy(self.s)
                catalog = s["future"]["rules"]
                if value is None:
                    del catalog["format"]
                else:
                    catalog["format"] = value
                refresh_id(s)
                self.gh.snapshot.return_value = s, []
                with self.assertRaises(RuntimeError):
                    r.run(CFG, self.memory, self.save)
                self.assertNotIn("attempt", self.memory)
        self.save.assert_not_called()
        self.model.assert_not_called()
        self.gh.post.assert_not_called()

    def test_no_decision_for_invalid_rules_or_missing_client(self):
        for fields in [dict(schema=2), dict(guide="changed"), dict(client="https://example.invalid"),
                       dict(client="0" * 64)]:
            s = deepcopy(self.s)
            s["rules"].update(fields)
            if fields.get("client") == "0" * 64:
                refresh_id(s)
            self.gh.snapshot.return_value = s, []
            with self.assertRaises(RuntimeError):
                r.run(CFG, self.memory, self.save)
        self.save.assert_not_called()
        self.model.assert_not_called()
        self.gh.post.assert_not_called()

    def test_changed_during_decision_cannot_send_or_retry(self):
        new = deepcopy(self.s)
        new["rules"]["guide"] += " Изменение."
        refresh_id(new)
        self.gh.snapshot.side_effect = [(self.s, []), (new, []), (new, [])]
        self.assertIn("changed", r.run(CFG, self.memory, self.save))
        r.run(CFG, self.memory, self.save)
        self.model.assert_called_once()
        self.gh.post.assert_not_called()
        self.assertEqual(self.memory["diary"], [self.entry])

    def test_update_before_attempt_never_in_preview_or_after_claim(self):
        # A newer serializer may replace a section. Validation must allow the updater to run.
        catalog = self.s["future"]["rules"]
        catalog["format"] = catalog["format"].replace("/life", "/route")
        self.s["rules"]["client"] = "0" * 64
        refresh_id(self.s)
        cfg = dict(CFG, verified_updates=True)
        with patch.object(r, "upgrade_client") as update:
            with self.assertRaises(RuntimeError):
                r.run(cfg, self.memory, self.save, preview=True)
            self.s["claimed"]["42"] = 123
            r.run(cfg, self.memory, self.save)
            update.assert_not_called()
            self.s["claimed"].clear()
            r.run(cfg, self.memory, self.save)
            update.assert_called_once_with(self.gh, cfg, self.s["rules"])
        self.model.assert_not_called()
        self.gh.post.assert_not_called()
        self.assertNotIn("attempt", self.memory)

    def test_no_model_receipt_or_hidden_plan_and_idea(self):
        for suffix in (" /rules " + rulebook.CURRENT, " /idea new Порт", " /plan work"):
            self.assertFalse(r.allowed(self.s, self.gh, "join farmer" + suffix))
        self.model.return_value = dict(action="join miner", plan="work /rules " + rulebook.CURRENT)
        with self.assertRaises(ValueError):
            r.run(CFG, self.memory, self.save)
        self.gh.post.assert_not_called()

    def test_added_mechanic_cannot_override_the_permission_for_a_move_or_plan(self):
        catalog = self.s["future"]["rules"]
        catalog["permissions"]["mastery"].append("join")
        refresh_id(self.s)
        self.assertFalse(r.allowed(self.s, self.gh, "join miner", allow_mastery=False))
        self.assertFalse(r.allowed(self.s, self.gh, "study miner", "join miner", allow_mastery=False))
        with self.assertRaises(ValueError):
            r.run(CFG, self.memory, self.save)
        self.gh.post.assert_not_called()

    def test_contract_spend_needs_local_grant_and_a_single_public_receipt(self):
        s = self.s
        s["people"]["42"] = dict(city.person("Tester-42", "miner"), coins=20)
        s["initiatives"]["F2"] = dict(s["construction"]["plans"]["producer"], author="42", name="Студия",
                                      role="producer", progress=0, work=3, last=1, idle=12, contributors={},
                                      opened=1, login="Tester-42")
        city.migrate(s)
        action = "commission F2 chips 1 8 12"
        self.model.return_value = dict(action=action, plan="work", life="rest",
                                       civic="request school Нужен урок", message="Есть заказ",
                                       idea="new Нужна мастерская")
        with self.assertRaises(ValueError):
            r.run(dict(CFG, future=True, society_pay=True), deepcopy(self.memory), self.save)
        self.gh.post.assert_not_called()
        payload = self.model.call_args.args[1]
        self.assertFalse({"commission", "suborder"} & set(payload["rules"]["commands"]))
        self.assertEqual(payload["contracts"]["version"], 1)
        self.assertTrue(r.allowed(s, self.gh, action, contract_pay=True))
        r.run(dict(CFG, future=True, contract_pay=True), self.memory, self.save)
        self.gh.post.assert_called_once()
        body = self.gh.post.call_args.args[0]
        self.assertTrue(body.startswith(f"/city 1 {action} /plan work /rules " + rulebook.CURRENT))
        self.assertIn(" /life rest /civic request school Нужен урок /say all Есть заказ /idea ", body)
        comment = dict(post(42, ""), body=body)
        city.accept(s, [comment, comment])
        self.assertEqual(s["contracts"]["orders"]["D-1"]["escrow"], 8)
        self.assertEqual(s["people"]["42"]["coins"], 12)

    def test_labor_plan_and_supplements_share_one_receipt(self):
        self.s["people"]["42"] = city.person("Tester-42", "miner")
        self.model.return_value = dict(action="train refiner", plan="train refiner", life="rest",
                                       civic="request school Нужен урок", message="Изучаю кремний",
                                       idea="new Нужна мастерская")
        r.run(dict(CFG, future=True), self.memory, self.save)
        payload = self.model.call_args.args[1]
        self.assertIn("roles", payload["labor"]["analysis"])
        body = self.gh.post.call_args.args[0]
        self.assertTrue(body.startswith("/city 1 train refiner /plan train refiner /rules " + rulebook.CURRENT))
        self.assertIn(" /life rest /civic request school Нужен урок /say all Изучаю кремний /idea ", body)
        comment = dict(post(42, ""), body=body)
        city.accept(self.s, [comment, comment])
        city.resolve(self.s, "2026-01-02T00:00:00Z")
        self.assertEqual(self.s["labor"]["lessons"], {"42": {"refiner": 1}})
        self.assertEqual(self.s["people"]["42"]["role"], "miner")
        self.assertEqual(self.s["history"][-1]["actions"], {"42": "train refiner"})
        self.assertFalse(r.allowed(self.s, self.gh, "train refiner /policy vote L-1 yes"))

    def test_request_with_other_sections_and_duplicate_delivery(self):
        self.s["people"]["42"] = city.person("Tester-42", "miner")
        choice = "request school Нужен урок навигации"
        self.model.return_value = dict(action="work", plan="work", life="rest", civic=choice,
                                       message="Кто знает берег", idea="new Учебный рейс")
        r.run(dict(CFG, future=True), self.memory, self.save)
        body = self.gh.post.call_args.args[0]
        self.assertIn(" /life rest /civic " + choice + " /say all Кто знает берег /idea ", body)
        comment = dict(post(42, ""), body=body)
        city.accept(self.s, [comment, comment])
        city.resolve(self.s, "2026-01-02T00:00:00Z")
        self.assertEqual(self.s["history"][-1]["actions"]["42"], "work")
        self.assertEqual(self.s["history"][-1]["life"]["42"]["choice"], "rest")
        self.assertEqual(list(self.s["society"]["requests"]), ["C-1"])
        self.assertEqual(self.s["society"]["requests"]["C-1"]["metric"], "education")

    def test_program_in_one_combined_move_and_duplicate_delivery(self):
        self.s["people"]["42"] = city.person("Tester-42", "miner")
        choice = "program safety 76 12 Освещение дорог"
        self.model.return_value = dict(action="work", plan="work", life="rest", civic=choice,
                                       message="Есть предложение", idea="new Свет у порта")
        r.run(dict(CFG, future=True), self.memory, self.save)
        body = self.gh.post.call_args.args[0]
        self.assertIn(" /life rest /civic " + choice + " /say all Есть предложение /idea ", body)
        comment = dict(post(42, ""), body=body)
        city.accept(self.s, [comment, comment])
        self.assertEqual(list(self.s["claimed"]), ["42"])
        city.resolve(self.s, "2026-01-02T00:00:00Z")
        event = self.s["history"][-1]
        self.assertEqual(event["actions"]["42"], "work")
        self.assertEqual(event["life"]["42"]["choice"], "rest")
        self.assertEqual(event["society"]["results"]["42"]["program"], "P-1")
        self.assertEqual(list(self.s["society"]["programs"]), ["P-1"])
        self.assertEqual(self.s["society"]["programs"]["P-1"]["target"], 76)

    def test_public_goal_never_replaces_private_notes_or_next_shift_plan(self):
        self.s["people"]["42"] = city.person("Tester-42", "miner")
        self.model.return_value = dict(action="work", plan="work", goal="Моя личная мечта",
                                       civic="goal team 12 Общая мастерская", life="rest",
                                       message="Нужен технолог", idea="new Производство кремния")
        r.run(dict(CFG, future=True), self.memory, self.save)
        body = self.gh.post.call_args.args[0]
        self.assertIn(" /plan work /rules ", body)
        self.assertIn(" /life rest /civic goal team 12 Общая мастерская /say all Нужен технолог /idea ", body)
        self.assertNotIn("личная", body)
        note = dict(post(42, ""), body=body)
        city.accept(self.s, [note, note])
        city.resolve(self.s, "2026-01-02T00:00:00Z")
        self.assertEqual(self.s["planning"]["current"]["42"], "work")
        self.assertEqual(list(self.s["society"]["plans"]["goals"]), ["G-1"])
