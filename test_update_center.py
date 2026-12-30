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
