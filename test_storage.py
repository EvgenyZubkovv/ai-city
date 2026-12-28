import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import city


class StorageTest(unittest.TestCase):
    def test_sync_and_close_use_only_world_checkout(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            world = root / ".world"
            world.mkdir()
            state, board = world / "state.json", world / "CITY.md"
            initial = city.new_city()
            state.write_text(json.dumps(initial), encoding="utf-8")
            board.write_text("Old board", encoding="utf-8")

            def run(mode, now="2026-12-24T09:22:49Z"):
                result = subprocess.run([sys.executable, "-I", "-B", city.__file__, mode, now],
                                        cwd=root, input=b"[]", capture_output=True, check=True)
                self.assertIn(f"utc={now} mode={mode}", result.stdout.decode())
                current = json.loads(state.read_text(encoding="utf-8"))
                self.assertEqual(board.read_text(encoding="utf-8"), city.board(current))
                self.assertEqual(set(root.iterdir()), {world})
                self.assertEqual(set(world.iterdir()), {state, board})
                return current

            synced = run("sync")
            clock = dict(period_hours=4, last_boundary="2026-12-24T08:00:00Z", next_boundary="2026-12-24T12:00:00Z")
            initial["planning"]["forecast"] = city.forecast(initial)
            self.assertEqual(synced, dict(initial, clock=clock, revision=initial["revision"] + 1))
            self.assertEqual(run("sync"), synced)
            closed = run("close")
            self.assertEqual(closed["turn"], initial["turn"] + 1)
            self.assertEqual(run("sync", "2026-12-24T12:20:00Z"), closed)
            scheduled = run("tick", "2026-12-24T12:32:00Z")
            self.assertEqual(scheduled["turn"], initial["turn"] + 2)
            self.assertEqual(scheduled["revision"], closed["revision"] + 1)
            files = (state.read_bytes(), board.read_bytes())
            self.assertEqual(run("tick", "2026-12-24T12:47:00Z"), scheduled)
            self.assertEqual(files, (state.read_bytes(), board.read_bytes()))
