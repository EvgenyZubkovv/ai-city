"""Public release receipts count accepted turns, never polls or retroactive attempts."""
from copy import deepcopy
import unittest

import city
import rulebook
from test_city import post


class CenterTest(unittest.TestCase):
    def setUp(self):
        self.s = city.new_city()

    def move(self, uid, action, receipt="", num=None):
        suffix = " /rules " + receipt if receipt else ""
        cmd = post(uid, action + suffix, self.s["turn"], num or self.s["turn"] * 100 + uid)
        city.accept(self.s, [cmd, cmd])

    def tick(self):
        city.resolve(self.s, "2026-01-01T10:00:00Z")

    def status(self, uid):
        return self.s["rules"]["updates"]["residents"][str(uid)]

    def test_release_during_shift_then_three_moves_without_receipt(self):
        self.move(1, "join miner", rulebook.CURRENT)
        old = "16.1-0123456789abcdef"
        self.s["rules"].pop("updates", None)
        self.s["rules"]["id"] = self.s["rules"]["reports"]["1"]["id"] = old
        before = deepcopy(self.s)
        city.migrate(self.s)
        for key in ("claimed", "history", "people", "stock", "firms", "treasury", "life"):
            self.assertEqual(self.s[key], before[key])
        self.assertEqual(self.status(1)["status"], "waiting")
        self.assertEqual(self.s["rules"]["reports"]["1"]["id"], old)
        self.assertEqual(self.s["rules"]["updates"]["since"], 1)
        self.assertIn(rulebook.CURRENT, city.board(self.s))
        for i in range(1, 4):
            self.tick()
            self.move(1, "work", old if i == 2 else "")
            self.assertEqual(self.status(1)["misses"], i)
            self.assertEqual(self.status(1)["status"], "attention" if i == 3 else "stale")
            state = deepcopy(self.s)
            city.migrate(self.s)
            self.assertEqual(self.s, state)
        self.tick()
        self.move(1, "work", rulebook.CURRENT)
        self.assertEqual(self.status(1)["status"], "current")
        self.assertEqual(self.status(1)["misses"], 0)

    def test_idle_return_and_departure(self):
        self.move(2, "join builder", rulebook.CURRENT)
        self.assertEqual(set(self.s["rules"]["updates"]["residents"]), {"2"})
        for _ in range(6):
            self.tick()
        self.assertEqual(self.status(2)["status"], "inactive")
        self.move(2, "work", rulebook.CURRENT)
        self.assertEqual(self.status(2)["status"], "current")
        self.tick()
        self.move(2, "leave")
        self.assertEqual(self.s["rules"]["updates"]["residents"], {})

    def test_denied_edited_and_repeated_moves_do_not_advance_the_counter(self):
        self.move(1, "join miner")
        self.tick()
        c = post(1, "work", 2, 550)
        city.accept(self.s, [post(1, "join imaginary", 2, 549), dict(c, updated_at="later"),
                             post(1, "work", 2, 551, "Bot"), post(1, "work", 1, 552)])
        self.assertEqual(self.status(1)["misses"], 1)
        city.accept(self.s, [c, c, post(1, "work", 2, 553)])
        self.assertEqual(self.status(1)["misses"], 2)

    def test_reissue_resets_only_release_tracking_and_preserves_receipts(self):
        from unittest.mock import patch
        self.move(1, "join farmer")
        self.move(2, "join miner", rulebook.CURRENT)
        old_claims = self.s["claimed"].copy()
        next_id = rulebook.CURRENT.split("-")[0] + "-0000000000000000"
        with patch.object(rulebook, "CURRENT", next_id):
            city.migrate(self.s)
            city.migrate(self.s)
        self.assertEqual(self.s["claimed"], old_claims)
        self.assertEqual(self.status(1), {"misses": 0, "status": "waiting"})
        self.assertEqual(self.status(2)["status"], "waiting")
        self.assertEqual(self.s["rules"]["reports"]["2"]["id"], rulebook.CURRENT)
        self.assertEqual(len(self.s["rules"]["updates"]["releases"]), 2)
        self.assertEqual(rulebook.missed(rulebook.CATALOG, next_id, rulebook.CURRENT),
                         rulebook.CATALOG["changes"][:1])

    def test_notice_for_every_client_without_changing_grants(self):
        from test_resident import CFG
        import resident
        for civic in (False, True):
            cfg = dict(CFG, future=civic)
            memory = dict(rules_id="14.0-1234567890123456", goal="Маяк")
            payload = resident.context(self.s, [], cfg, memory)
            rules = payload["rules"]
            self.assertEqual(rules["notice"]["count"], len(rules["changes"]))
            self.assertEqual(rules["notice"]["id"], rulebook.CURRENT)
            self.assertEqual([x["edition"] for x in rules["changes"]][-2:], ["16.1", "16.0"])
            self.assertEqual("develop" in rules["commands"], civic)
            self.assertNotIn("leave", rules["commands"])
            self.assertEqual(memory["goal"], "Маяк")
            self.assertIsNone(rulebook.instructions(self.s, cfg, rulebook.CURRENT)["notice"])
            self.assertEqual(rulebook.instructions(self.s, cfg, None)["changes"], rulebook.CATALOG["changes"])

    def test_mid_shift_notice_never_reserves_another_decision_or_updates_code(self):
        from unittest.mock import Mock, patch
        from test_resident import CFG
        import resident
        self.move(42, "join miner")
        client = resident.GitHub(CFG)
        client.snapshot = Mock(return_value=(self.s, []))
        client.post = Mock()
        memory = dict(rules_id="16.1-0123456789abcdef", diary=[])
        old = deepcopy(memory)
        with (patch.object(resident, "GitHub", return_value=client),
              patch.object(resident, "think") as model,
              patch.object(resident, "upgrade_client") as upgrade):
            msg = resident.run(CFG, memory, Mock())
        self.assertIn(rulebook.CURRENT, msg)
        self.assertEqual(memory, old)
        model.assert_not_called()
        upgrade.assert_not_called()
        client.post.assert_not_called()
