"""Offline exercise on a three-resident snapshot before the first organisation opens."""
from collections import Counter
import json
from pathlib import Path
import sys

import city
from check_mastery import batch, prepare
from check_society import audit


def choices(i, data):
    if i == 0:
        return ("request clinic Нужен приём", "found health open 0 1 12 Центр | Приём и уроки",
                "found safety open 0 1 12 Дозор | Помощь в пути")
    if i == 1:
        return "", "respond C-1 O-1 1 free", "service O-2 quality all Спасатели"
    if i == 2:
        return "request school Нужен урок", "service O-1 education all Урок", "service O-2 ecology all Берег"
    if i == 3:
        return "", "respond C-2 O-1 2 free", "join O-1"
    if i == 4:
        return "", "join O-2", ""
    cycle, t = divmod(i - 5, 20)
    if t in (0, 1):
        return "", "give O-1 4", "give O-2 4"
    directions = ("clinic", "school", "safety", "rescue", "O-2 3", "clinic")
    if t in (2, 4, 6, 8, 10, 12):
        return f"request {directions[t//2-1]} Прошу помощи", "", ""
    if t == 14:
        return "request rescue Ожидаю спасателей", "", ""
    if t >= 15:
        return "", "", ""
    key, = data["requests"]
    service = ("O-1 1", "O-1 2", "O-2 1", "O-2 2", "O-2 3", "O-1 1")[t//2-1]
    command = f"respond {key} {service}"
    if t == 13:
        return f"cancel {key}", command, ""
    if t == 11:
        command += " free"
    # Two competing members, sometimes with the requester absent.
    return None if t == 11 and cycle % 10 == 0 else "", command, command


def play(snapshot, turns):
    s = prepare(snapshot)
    ids = [k for k, p in s["people"].items() if not p["local"]]
    data = s["society"]
    assert len(ids) == 3 and data["next_id"] == data["next_request"] == 1, "Use a pre-service snapshot"
    counts, low, high, closed = Counter(), {}, {}, set()
    for i in range(turns):
        commands = choices(i, data)
        comments = batch(s, {k: "work" + (" /civic " + v if v else "")
                             for k, v in zip(ids, commands) if v is not None})
        due = s["clock"]["next_boundary"]
        city.advance(s, comments + comments, "tick", due)
        row = s["history"][-1]
        assert len(row["moves"]) == len(comments)
        audit(s, row, counts, low, high)
        assert not closed.intersection(data["requests"])
        assert len(data["request_log"]) <= 24
        assert len({c["author"] for c in data["requests"].values()}) == len(data["requests"]) <= 48
        assert min(s["stock"].values()) >= 0 and min(p["coins"] for p in s["people"].values()) >= 0
        assert s["treasury"]["available"] >= 0
        for profile in s["life"]["profiles"].values():
            assert all(0 <= profile[k] <= 100 for k in ("health", "mood", "fatigue"))
        for rec in data["request_log"]:
            if rec["turn"] != row["turn"]:
                continue
            assert rec["id"] not in closed
            closed.add(rec["id"])
            counts[rec["status"]] += 1
            if rec["status"] == "served":
                counts[rec["mode"]] += 1
                assert rec["provider"] != rec["author"] and rec["author"] in row["moves"]
                assert rec["cost"] == rec["wage"] == int(rec["mode"] == "fund")
        assert len(closed) + len(data["requests"]) == data["next_request"] - 1
        if i % 100 == 0 or i == turns - 1:
            before = json.dumps(s, sort_keys=True)
            city.advance(s, comments, "tick", due)
            assert before == json.dumps(s, sort_keys=True)
    fund = sum(g["balance"] for g in data["groups"].values())
    assert counts["paid"] == fund + counts["cost"] + counts["wage"]
    assert counts["served"] == sum(g["served"] for g in data["groups"].values())
    if turns >= 100:
        assert all(counts[k] for k in ("fund", "free", "cancelled", "expired", "declined"))
        assert all(v["count"] for g in data["groups"].values() for v in g["services"])
    print(turns, "turns, requests", data["next_request"]-1, "open", len(data["requests"]),
          "balance", fund, dict(counts), "ranges", low, high)


if __name__ == "__main__":
    play(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")), int(sys.argv[2]))
