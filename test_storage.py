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

            def run(mode):
                subprocess.run([sys.executable, "-I", "-B", city.__file__, mode],
                               cwd=root, input=b"[]", check=True)
                current = json.loads(state.read_text(encoding="utf-8"))
                self.assertEqual(board.read_text(encoding="utf-8"), city.board(current))
                self.assertEqual(set(root.iterdir()), {world})
                self.assertEqual(set(world.iterdir()), {state, board})
                return current

            synced = run("sync")
            self.assertEqual(synced, dict(initial, revision=initial["revision"] + 1))
            self.assertEqual(run("sync"), synced)
            self.assertEqual(run("close")["turn"], initial["turn"] + 1)
