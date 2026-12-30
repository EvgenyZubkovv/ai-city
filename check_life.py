"""Replay only in memory. From either checkout run python3 -B - STATE [--shop] < check_life.py."""
import argparse
from collections import Counter
from copy import deepcopy
import json
from pathlib import Path

import city
from check_mastery import batch, prepare


def simulate(s, shopping, steps):
    """Sample decisions for the experiment only. No strategies in the engine."""
    people = s["people"]
    users = [uid for uid, p in people.items() if not p["local"]]
    if len(users) < 2:
        raise ValueError("Supply a copy with at least two residents")
    first = s["built"]
    makers = {f["owner"] for f in s["firms"].values()}
    seller = next((k for k in users if k in makers and people[k]["role"] == "producer"), users[0])
    buyer = next(k for k in users if k != seller)
    count = Counter()
    before = s.get("life", {}).get("spent", 0)
    for i in range(steps):
        turn = s["turn"]
        orders = dict.fromkeys(users, "work")
        if shopping:
            life = s["life"]
            for uid in users:
                a = life["profiles"][uid]
                bal = people[uid]["coins"]
                repair = next((k for k, v in a["bag"].items() if v["condition"] <= 15
                               and "maker" not in v and k not in life["offers"]), None)
                worn = next((k for k, v in a["bag"].items() if v["condition"] == 0
                             and v.get("maker") == seller), None)
                offer = next((k for k, v in life["offers"].items() if v["seller"] == seller), None)
                if (uid == seller and i % 80 == 30 and uid in makers and not offer
                        and s["stock"]["wood"] > 14 and len(life["profiles"][buyer]["bag"]) < 22):
                    orders[uid] = "produce gloves"
                    continue
                if uid == seller and i % 80 == 31 and a["bag"]:
                    item = next((k for k, v in a["bag"].items() if v.get("maker") == seller and k not in life["offers"]), None)
                    if item:
                        orders[uid] += " /life sell " + item + " 6"
                        continue
                if uid == buyer and offer and bal >= 6 and len(a["bag"]) < 22:
                    choice = f"take {offer} 6"
                elif worn:
                    choice = "recycle " + worn
                elif repair and bal >= 15:
                    choice = "repair " + repair
                elif bal >= 80 and a["home"] == "dorm":
                    choice = "home house"
                elif bal >= 12 and a["home"] == "house" and not a["furniture"]:
                    choice = "fit bed"
                elif bal >= 50 and "ride" not in a["equipped"]:
                    choice = "buy bike"
                elif bal >= 50 and "tool" not in a["equipped"]:
                    choice = "buy " + {"builder": "hammer", "miner": "pick"}.get(people[uid]["role"], "camera")
                elif i % 6 == 0 and bal >= 10:
                    choice = "visit meal"
                elif i % 4 == 0:
                    choice = "rest"
                else:
                    continue
                orders[uid] += " /life " + choice
        due = s["clock"]["next_boundary"]
        comments = batch(s, orders)
        if i % 125 == 0:
            city.advance(s, comments, "sync", s["opened"])
            saved = deepcopy(s)
            city.advance(s, comments, "sync", s["opened"])
            prediction = city.forecast(s)["current"]
            assert saved == s
        city.advance(s, comments + comments, "tick", due)
        row = s["history"][-1]
        assert s["turn"] == turn + 1 and row["moves"] == {str(c["user"]["id"]): c["id"] for c in comments}
        if i % 125 == 0:
            assert prediction["end"] == s["stock"]
            saved = deepcopy(s)
            city.advance(s, comments, "tick", due)
            assert saved == s
        for receipt in row.get("life", {}).values():
            count["debits"] += receipt["paid"]
            count["net"] += receipt.get("net", 0)
            for k in ("bought", "made", "seller", "error", "blocked"):
                count[k] += int(k in receipt)
        if shopping:
            assert life["spent"] - before == count["debits"] - count["net"]
            ids = [k for a in life["profiles"].values() for k in a["bag"]]
            assert len(ids) == len(set(ids))
            for k, v in life["offers"].items():
                assert k in life["profiles"][v["seller"]]["bag"]
        assert min(s["stock"].values()) >= 0 and min(p["coins"] for p in people.values()) >= 0
        t = s["treasury"]
        assert t["taxes"] + t["fees"] == t["spent"] + t["available"] + t["reserved"]
        count["food_empty"] += int(not s["stock"]["food"])
        count["energy_empty"] += int(not s["stock"]["energy"])
    return dict(steps=steps, shopping=shopping, built=s["built"]-first, progress=s["progress"],
                stock=s["stock"], coins=sum(people[k]["coins"] for k in users), counts=dict(count))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("state", type=Path)
    parser.add_argument("--shop", action="store_true")
    parser.add_argument("--steps", type=int, default=5000)
    args = parser.parse_args()
    state = json.loads(args.state.read_text(encoding="utf-8"))
    print(json.dumps(simulate(prepare(state), args.shop, args.steps), sort_keys=True))
