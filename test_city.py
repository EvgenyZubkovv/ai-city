import copy
import unittest
from city import accept, new_city, resolve, seats, board, JOBS


def post(uid, command, turn=1, num=None, kind="User"):
    return {"id": num or uid, "created_at": "2026-01-02T00:00:00Z",
            "updated_at": "2026-01-02T00:00:00Z", "body": f"/city {turn} {command}",
            "user": {"type": kind, "login": f"Tester-{uid}", "id": uid}}


class CityTest(unittest.TestCase):
    def setUp(self):
        self.s = new_city()

    def close(self):
        resolve(self.s, "2026-01-01T10:00:00Z")

    def test_competing_and_repeat(self):
        comments = [post(2, "join builder"), post(1, "join builder"), post(1, "leave", num=3)]
        accept(self.s, comments)
        self.assertTrue(self.s["people"]["1"]["staff"])
        self.assertFalse(self.s["people"]["2"]["staff"])
        self.assertEqual(seats(self.s, "builder"), 0)
        before = copy.deepcopy(self.s)
        accept(self.s, comments)
        self.assertEqual(before, self.s)

    def test_student(self):
        accept(self.s, [post(1, "study fisher")])
        self.close()
        self.assertEqual(self.s["people"]["1"]["level"], 1)
        accept(self.s, [post(1, "work", 2)])
        self.close()
        self.assertEqual(self.s["people"]["1"]["level"], 2)
        accept(self.s, [post(1, "join fisher", 3)])
        self.assertTrue(self.s["people"]["1"]["staff"])

    def test_inactive(self):
        accept(self.s, [post(1, "join teacher")])
        self.close()
        p = self.s["people"]["1"]
        before = p.copy()
        control = copy.deepcopy(self.s)
        del control["people"]["1"]
        for _ in range(30):
            self.close()
            resolve(control, "2026-01-01T10:00:00Z")
            self.assertEqual(self.s["stock"], control["stock"])
        self.assertEqual(p, dict(before, detail="Смена пропущена", streak=0))
        self.assertIn("временно неактивен", board(self.s))
        self.assertEqual(seats(self.s, "teacher"), self.s["limits"]["teacher"] - 2)
        accept(self.s, [post(1, "work", self.s["turn"])])
        self.assertEqual(p["action"], "work")
        self.assertNotIn("временно неактивен", board(self.s))
        self.close()
        self.assertGreater(p["coins"], before["coins"])

    def test_absence_pauses_lessons(self):
        accept(self.s, [post(1, "study teacher")])
        self.close()
        p = self.s["people"]["1"]
        for _ in range(10):
            self.close()
        self.assertEqual(p["level"], 1)
        self.assertEqual(p["coins"], 1)
        accept(self.s, [post(1, "work", self.s["turn"])])
        self.close()
        self.assertIn("teacher", p["skills"])

    def test_filter(self):
        edit = post(6, "join fisher")
        edit["updated_at"] = "changed"
        accept(self.s, [edit, post(1, "join teacher; fail"), post(2, "join teacher", 2),
                        post(3, "join fisher", kind="Bot"), post(4, "unknown"),
                        post(5, "join teacher\n/city 1 leave"), post(7, "join <script>")])
        self.assertFalse(self.s["claimed"])

    def test_new_seat(self):
        accept(self.s, [post(1, "join farmer")])
        self.close()
        accept(self.s, [post(1, "leave", 2), post(2, "join farmer", 2)])
        self.assertTrue(self.s["people"]["2"]["staff"])
        self.assertIn("Tester-2", board(self.s))

    def test_starvation(self):
        self.s["stock"]["food"] = 0
        accept(self.s, [post(i, "study teacher") for i in range(1, 10)])
        self.close()
        self.assertEqual(self.s["progress"], 0)

    def test_continuous(self):
        for _ in range(500):
            self.close()
            self.assertGreaterEqual(min(self.s["stock"].values()), 0)
            for role in JOBS:
                self.assertEqual(seats(self.s, role), self.s["limits"][role] - 1)
        self.assertGreater(self.s["built"], 60)
        self.assertEqual(len(self.s["history"]), 28)
        self.assertEqual(len(self.s["news"]), 60)
