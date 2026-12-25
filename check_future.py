"""Replay a synthetic civic life cycle on a copy, never post or run a model."""
import argparse
from copy import deepcopy
import json
from pathlib import Path

import city
from test_city import post

SHIP = "craft u-shipwright Судостроитель builder wood:3,energy:1 u-ship:1 Судно"


def actions(i, code):
    moves = ["work"] * 3
    if not i:
        return ["join forester", "join engineer", "join farmer"]
    if i == 9:
        moves[2] = "join u-shipwright"
    if i in (14, 15, 16):
        moves[:2 if i < 16 else 1] = ["develop I-2"] * (2 if i < 16 else 1)
    if i == 17:
        moves[0] = "propose u-shipwright J2 Верфь"
    if i == 18:
        moves[1:] = ["vote J2 yes"] * 2
    if i in (19, 20, 21):
        moves = ["build J2"] * 3

    cycle, phase = divmod(i, 20)
    if i < 20:
        extras = {5: (0, "new Наладить выпуск судов"), 6: (1, "reply I-1 Найду древесину"),
                  7: (0, "poll I-1 " + SHIP), 11: (1, "new Отправиться на восток"),
                  12: (1, "poll I-2 island u-ship Восточный")}
        if i in extras:
            n, extra = extras[i]
            moves[n] += " /idea " + extra
        if i == 8:
            moves[1:] = ["work /idea vote I-1 yes"] * 2
        if i == 13:
            moves[0] = moves[2] = "work /idea vote I-2 yes"
    elif phase == 1:
        moves[0] += f" /idea new Запас на сезон {cycle}"
    elif phase == 2:
        moves[1] += f" /idea support {code}"
    elif phase == 3:
        moves[0] += f" /idea poll {code} stock food {90000+cycle}"
    elif phase == 4:
        moves[1:] = [f"work /idea vote {code} " + ("no" if cycle % 2 else "yes")] * 2
    return moves


def check(initial):
    s = deepcopy(initial)
    city.advance(s, [], "sync", s["opened"] or "2026-01-01T01:00:00Z")
    city.advance(s, [], "tick", s["clock"]["next_boundary"])
    assert s["history"][-1]["moves"] == initial["claimed"]
    f = s["future"]
    if f["next_id"] != 1 or f["regions"]:
        raise ValueError("Use an island before the first idea")
    users = [920001, 920002, 920003]
    assert not set(map(str, users)).intersection(s["people"]) and "test-food" not in s["people"]
    s["people"]["test-food"] = city.person("Ада", "farmer", True)
    code = None
    count = spent = rejected = 0
    for i in range(500):
        turn, at, due = s["turn"], s["opened"], s["clock"]["next_boundary"]
        if i % 20 == 1:
            code = f'I-{f["next_id"]}'
        batch = [dict(post(uid, action, turn, 10**12 + turn * 3 + n), created_at=at, updated_at=at)
                 for n, (uid, action) in enumerate(zip(users, actions(i, code)))]
        city.advance(s, batch, "sync", at)
        assert s["claimed"] == {str(uid): c["id"] for uid, c in zip(users, batch)}, (i, batch)
        assert all(r["action"] != "invalid" for r in f["submissions"].values()), i
        frozen = deepcopy(s)
        views = city.forecast(s)
        prediction = views["current"]
        published = dict(s, planning=dict(s["planning"], forecast=views))
        assert "## Будущее города" in city.board(published)
        city.advance(s, batch, "sync", at)
        assert s == frozen
        city.advance(s, batch, "tick", due)
        row = s["history"][-1]
        assert row["moves"] == frozen["claimed"]
        assert s["stock"] == prediction["end"] and min(s["stock"].values()) >= 0
        report = row.get("future", {})
        count += len(report.get("submissions", {}))
        spent += report.get("works", {}).get("I-2", {}).get("spent", {}).get("u-ship", 0)
        rejected += sum(r["state"] == "rejected" for r in report.get("decisions", {}).values())
        frozen = deepcopy(s)
        city.advance(s, batch, "tick", due)
        assert s == frozen
    assert len(f["regions"]) == spent == 1 and rejected == 12
    assert s["initiatives"]["J2"]["completed"] and s["land"]["buildings"]["site-j2"]["name"] == "Верфь"
    assert initial["turn"] + 501 == s["turn"] and f["next_id"] == 27
    print(f"500 shifts, {count} contributions, 26 ideas, {rejected} rejections. "
          "One ship consumed, J2 shipyard completed. Forecast and every retry verified.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", nargs="?", type=Path)
    path = parser.parse_args().snapshot
    check(json.loads(path.read_text(encoding="utf-8")) if path else city.new_city())
