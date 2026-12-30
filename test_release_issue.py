"""In-memory GitHub. These tests never use the network or a token."""
from copy import deepcopy
from unittest import TestCase
from unittest.mock import Mock, patch
import json
import subprocess

import city
import release_issue as ri
import rulebook
from test_city import post


class GitHub:
    bot = dict(id=ri.BOT_ID, type="Bot")
    user = dict(id=18, type="User", login="PrivateLogin")

    def __init__(self):
        self.items = [dict(number=1, title=ri.TITLE, user=self.bot, body=ri.TOPIC),
                      dict(number=4, title=ri.TITLE, user=self.user, body=ri.TOPIC),
                      dict(number=5, pull_request={}, user=self.bot, body=ri.TOPIC)]
        self.comments = []
        self.moves = {}
        self.posts = []

    def __call__(self, path, *, post=None, pages=False):
        if post is not None:
            self.posts.append(path)
            if path == ri.ISSUES:
                item = dict(number=20, user=self.bot, state="open", **post)
                self.items.append(item)
                return item
            if path == ri.ISSUES + "/20/comments":
                item = dict(user=self.bot, **post)
                self.comments.append(item)
                return item
            raise AssertionError(path)
        if path == ri.ISSUES + "?state=all&per_page=100" and pages:
            return self.items
        if path == ri.ISSUES + "/20/comments?per_page=100" and pages:
            return self.comments
        return self.moves[path]


class AnnouncementTest(TestCase):
    def setUp(self):
        self.enterContext(patch("builtins.print"))
        self.s = city.new_city()
        self.api = GitHub()

    def publish(self):
        before = deepcopy(self.s)
        ri.publish(self.s, self.api)
        self.assertEqual(self.s, before)

    def test_create_once_ignore_forged_markers_and_replay(self):
        self.api.comments.append(dict(user=self.api.user, body="<!-- ai-city:release " + rulebook.CURRENT + " -->"))
        self.publish()
        self.publish()
        self.assertEqual(self.api.posts, [ri.ISSUES, ri.ISSUES + "/20/comments"])
        self.assertIn(rulebook.CURRENT, self.api.comments[-1]["body"])
        self.assertIn(rulebook.CATALOG["changes"][0]["title"], self.api.comments[-1]["body"])
        self.assertNotIn("PrivateLogin", self.api.comments[-1]["body"])

    def test_catch_up_after_lost_post_response_and_skipped_release(self):
        self.s["rules"]["updates"]["releases"].append(dict(
            id="16.1-0123456789abcdef", editions=["16.1", "16.0"], turn=1))

        def lost(*a, **kw):
            row = self.api(*a, **kw)
            if kw.get("post") and a[0].endswith("/comments"):
                raise TimeoutError
            return row

        with self.assertRaises(TimeoutError):
            ri.publish(self.s, lost)
        self.publish()
        self.assertEqual(len(self.api.comments), 2)
        self.assertIn("16.0", self.api.comments[0]["body"])
        self.assertIn(rulebook.CURRENT, self.api.comments[1]["body"])

    def test_channel_closed_or_ambiguous_never_replaced(self):
        self.publish()
        channel = self.api.items[-1]
        self.api.comments.clear()
        channel["state"] = "closed"
        self.publish()
        self.assertFalse(self.api.comments)
        self.api.items.append(dict(channel, number=21))
        with self.assertRaises(ValueError):
            self.publish()
        self.assertEqual(len(self.api.posts), 2)

    def test_mismatch_and_old_snapshot_no_writes(self):
        with patch.object(rulebook, "CURRENT", "other"):
            self.publish()
        del self.s["rules"]
        self.publish()
        self.assertFalse(self.api.posts)

    def play(self, uid, name=None):
        turn = self.s["turn"]
        c = post(uid, "join miner" if turn == 1 else "work", turn, 100 * turn + uid)
        city.accept(self.s, [c, c])
        c["issue_url"] = f"https://api.github.com/{ri.ISSUES}/1"
        if name:
            c["user"]["login"] = name
        self.api.moves[ri.ISSUES + "/comments/" + str(c["id"])] = c
        return c

    def test_reminder_only_after_three_distinct_moves_in_one_release(self):
        self.publish()
        for turn in range(1, 4):
            self.play(2, "Old-2")
            self.play(3, "bad @someone")
            other = self.play(4)
            other["user"]["id"] = 82
            self.play(5)["issue_url"] += "0"
            self.play(6)["user"]["type"] = "Bot"
            self.publish()
            self.assertEqual(len(self.api.comments), 1 if turn < 3 else 2)
            city.resolve(self.s, "2026-01-01T10:00:00Z")
        self.publish()
        self.assertEqual(len(self.api.comments), 2)
        self.assertIn("@Old-2", self.api.comments[-1]["body"])
        self.assertEqual(self.api.comments[-1]["body"].count("@"), 1)
        self.assertIn("UPDATES.md", self.api.comments[-1]["body"])
        self.assertNotIn("/city", self.api.comments[-1]["body"])

    def test_no_late_ping_after_inactivity_or_current_receipt(self):
        for _ in range(3):
            self.play(7)
            city.resolve(self.s, "2026-01-01T10:00:00Z")
        inactive = deepcopy(self.s)
        city.accept(self.s, [post(7, "work /rules " + rulebook.CURRENT, 4)])
        self.publish()
        self.s = inactive
        for _ in range(6):
            city.resolve(self.s, "2026-01-01T10:00:00Z")
        self.publish()
        self.assertEqual(len(self.api.comments), 1)

    def test_deleted_move_cannot_block_other_owners(self):
        for _ in range(3):
            self.play(2)
            self.play(3)
            city.resolve(self.s, "2026-01-01T10:00:00Z")

        def deleted(path, **kw):
            if path.endswith("/comments/302"):
                raise subprocess.CalledProcessError(1, ["gh"])
            return self.api(path, **kw)

        ri.publish(self.s, deleted)
        self.assertIn("@Tester-3", self.api.comments[-1]["body"])
        self.assertNotIn("@Tester-2", self.api.comments[-1]["body"])

    def test_pagination_and_markdown_are_safe(self):
        with patch.object(ri.subprocess, "run") as run:
            path = ri.ISSUES + "?per_page=100"
            run.side_effect = [Mock(stdout=json.dumps(list(range(100)))), Mock(stdout="[100]"),
                               Mock(stdout="[]"), Mock(stdout="{}")]
            self.assertEqual(ri.api(path, pages=True), list(range(101)))
            self.assertEqual(run.call_args.args[0][-1], path + "&page=2")
            self.assertEqual(ri.api(path, pages=True), [])
            with self.assertRaises(ValueError):
                ri.api(path, pages=True)
        text = ri.plain("#1 @all\n<!-- ai-city:release -->")
        self.assertNotIn("@", text)
        self.assertNotIn("\n", text)
        self.assertNotIn("<!--", text)
