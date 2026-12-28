"""Run in each checkout with python3 -B < check_workplace_balance.py. No live access."""
import json

import city
from check_mastery import prepare, simulate
from test_city import post


def newcomers():
    s = city.new_city()
    city.accept(s, [post(1, "join miner"), post(2, "join baker")])
    assert s["claimed"] == {"1": 1, "2": 2}
    first = prepare(s)
    for uid in s["claimed"]:
        wins = [key for key, award in first["mastery_firsts"].items() if award["uid"] == uid]
        print(first["people"][uid]["role"], wins, first["history"][-1]["mastery"][uid]["sources"])

    def inspect(i, state):
        for uid in s["claimed"]:
            gained = state["history"][-1].get("mastery", {}).get(uid, {}).get("sources", {})
            if "workplaces" in state:
                assert gained.get("first_achievement", 0) <= 5
                role = state["people"][uid]["role"]
                sites = state["workplaces"]
                assert sites["assignments"][uid] == sites["roles"][role]["site"]
                assert sites["roles"][role]["temporary"]
        assert not state["initiatives"] and not state["firms"]
        assert all(state["mastery_firsts"][k] == v for k, v in first["mastery_firsts"].items())

    for choice in ("work", "focus"):
        print(json.dumps(simulate(s, 5000, choice, observe=inspect), ensure_ascii=False))


if __name__ == "__main__":
    newcomers()
