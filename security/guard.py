"""Read-only format checks shared by the independent archive and minimal state publisher.

Standard library only. Never import game modules or execute anything from a snapshot.
"""
import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import re
import shutil

FILES = {"state.json": 12_000_000, "CITY.md": 1_000_000}
SHA = re.compile("[0-9a-f]{40}")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def utc(value):
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def unique(pairs):
    data = dict(pairs)
    require(len(data) == len(pairs), "Duplicate JSON field")
    return data


def decode(raw):
    def invalid(_):
        raise ValueError("Non-finite number")
    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique, parse_constant=invalid,
                      parse_float=invalid)


def natural(*numbers):
    require(all(type(n) is int and n >= 0 for n in numbers), "Expected nonnegative integers")


def contracts(s):
    data = s.get("contracts")
    if data is None:  # Prior to rules 23.0.
        return
    orders = data["orders"]
    require(data["version"] == 1 and len(orders) <= 48 and len(data["archive"]) <= 48,
            "Invalid contract register")
    for code, row in orders.items():
        natural(row["quantity"], row["price"], row["remaining"], row["escrow"], row["closes"])
        require(code == row["id"] and 0 < row["remaining"] <= row["quantity"] <= 12
                and 0 < row["price"] <= 9 and row["escrow"] == row["remaining"] * row["price"]
                and row["buyer"] != row.get("supplier") and row["closes"] >= s["turn"]
                and row["resource"] in s["resources"] and row["resource"] not in ("food", "energy")
                and row["site"] in s["initiatives"] and (row["dest"] == row["site"] or row["dest"] in orders),
                "Invalid contract escrow or destination")
        if "booking" in row:
            owner = row["supplier"]
            require(owner in s["claimed"] and s["people"][owner]["action"] == "deliver " + code,
                    "Unconfirmed delivery")
    for dest, goods in data["stores"].items():
        natural(*goods.values())
        require((dest in orders or dest in s["initiatives"]) and goods and min(goods.values()) > 0
                and goods.keys() <= s["resources"].keys() - {"food", "energy"}, "Invalid private stock")
    for row in data["archive"]:
        natural(row["paid"], row["refund"], row.get("forfeit", 0), row["quantity"], row["price"])
        require(row["paid"] + row["refund"] + row.get("forfeit", 0) == row["quantity"] * row["price"],
                "Contract payments do not reconcile")


def validate(s):
    natural(s["turn"], s["revision"], s["progress"], s["built"], *s["stock"].values())
    turn = s["turn"]
    require(turn and s["revision"] and s["stock"], "Empty state")
    clock = s["clock"]
    last, due = (utc(clock[k]) for k in ("last_boundary", "next_boundary"))
    require(clock["period_hours"] == 4 and last.hour % 4 == 0 and not last.minute and not last.second
            and due - last in (timedelta(hours=4), timedelta(hours=8)) and utc(s["opened"]) < due,
            "Unexpected four-hour clock")
    history = s["history"]
    require(len(history) <= 28 and [h["turn"] for h in history] == list(range(turn-len(history), turn))
            and (turn == 1 or history and history[-1]["boundary"] == clock["last_boundary"]),
            "Non-contiguous history or receipt")
    seen = set()
    for claims in [h["moves"] for h in history] + [s["claimed"]]:
        for uid, comment in claims.items():
            require(re.fullmatch(r"[1-9][0-9]{0,19}", uid) and type(comment) is int and comment > 0
                    and comment not in seen, "Invalid or duplicate move receipt")
            seen.add(comment)
    for uid, person in s["people"].items():
        natural(person["coins"], person["level"], person["last"], person.get("xp", 0))
        require(person["last"] <= turn and (person["local"] or
                (re.fullmatch(r"[1-9][0-9]{0,19}", uid) and bool(person["action"]) == (uid in s["claimed"]))),
                "Inconsistent resident or action")
    for pending in (s["life"]["pending"], s.get("society", {}).get("pending", {})):
        require(pending.keys() <= s["claimed"].keys(), "Orphan pending action")
    t, laws, orders = s["treasury"], s["laws"], s["market"]["orders"]
    contracts(s)
    for row in orders.values():
        natural(row["remaining"], row["price"], row["quantity"], row["opens"], row["closes"])
        require(0 < row["remaining"] <= row["quantity"] and row["price"]
                and row["opens"] <= row["closes"] and row["resource"] in s["resources"], "Invalid order")
    for site in s["initiatives"].values():
        natural(site["progress"], site["work"])
        require(site["work"] and site["progress"] <= site["work"] * len(site["stages"]), "Invalid building progress")
        if "funding" in site:
            funding = site["funding"]
            natural(funding["budget"], funding["paid"])
            require(funding["paid"] <= funding["budget"], "Building over budget")
    for channel, ad in s["media"]["ads"].items():
        natural(ad["opens"], ad["expires"], ad["price"], ad.get("paid", 0))
        require(channel in s["media"]["channels"] and ad["firm"] in s["firms"]
                and ad["opens"] <= ad["expires"] and ad.get("paid", ad["price"]) == ad["price"]
                and 0 < ad["price"] <= 3, "Invalid media contract")
    for firm in s["firms"].values():
        require(firm["owner"] in s["people"], "Orphan firm")
    holds = [p["funding"]["budget"] - p["funding"]["paid"] for p in s["initiatives"].values()
             if "funding" in p and not p.get("completed")]
    holds += [p["budget"] for p in laws["proposals"].values()]
    holds += [p.get("remaining", 0) for p in laws["active"].values()]
    holds += [o["remaining"] * o["price"] for o in orders.values() if "law" in o]
    holds += [p["grant"] for p in s["science"]["projects"].values()]
    natural(*holds, *(t[k] for k in ("taxes", "fees", "spent", "available", "reserved")))
    require(t["reserved"] == sum(holds) and t["taxes"]+t["fees"] == t["spent"]+sum(holds)+t["available"],
            "Treasury reconciliation failed")
    for obj in [*s["initiatives"].values(), *laws["proposals"].values(), *s["science"]["projects"].values(),
                *s["future"]["ideas"].values()]:
        if obj.get("ballot", {}).get("state") == "open":
            vote = obj["ballot"]
            require(vote["votes"].keys() <= set(vote["electorate"])
                    and len(vote["electorate"]) == len(set(vote["electorate"]))
                    and set(vote["votes"].values()) <= {"yes", "no"}, "Invalid electorate")
    for group in s.get("society", {}).get("groups", {}).values():
        natural(*(group[k] for k in ("balance", "income", "costs", "payroll", "grants")))
        require(group["balance"] == group["income"]-group["costs"]-group["payroll"]-group["grants"]
                and group["served"] == sum(x["count"] for x in group["services"]), "Fund mismatch")
    return s


def pair(files, folder):
    require(set(files) == FILES.keys(), "Unexpected files")
    for name, limit in FILES.items():
        require(0 < len(files[name]) <= limit, "Unexpected file size")
    require(files["CITY.md"].decode("utf-8").strip(), "Missing board")
    s = validate(decode(files["state.json"]))
    if folder:
        folder.mkdir(parents=True, exist_ok=False)
        for name, raw in files.items():
            (folder/name).write_bytes(raw)
    return s


def read(folder):
    require(not folder.is_symlink() and {p.name for p in folder.iterdir()} - {".git"} == FILES.keys(),
            "Invalid state directory")
    for name, limit in FILES.items():
        p = folder/name
        require(not p.is_symlink() and p.is_file() and p.stat().st_size <= limit, "Unsafe state file")
    return pair({n: (folder/n).read_bytes() for n in FILES}, None)


def digest(folder):
    return {n: hashlib.sha256((folder/n).read_bytes()).hexdigest() for n in FILES}


def transition(old, new):
    require(new["revision"] == old["revision"] + 1 and new["turn"] in (old["turn"], old["turn"]+1),
            "Revision mismatch")
    if old["turn"] == new["turn"]:
        require(all(old[k] == new[k] for k in ("history", "opened", "clock")), "Unexpected settlement")
        claims = new["claimed"]
        for uid in old["claimed"]:
            person = old["people"].get(uid)
            if person:
                require(new["people"][uid]["action"] == person["action"], "Lost action")
            for key in ("life", "society"):
                previous = old.get(key, {}).get("pending", {}).get(uid)
                if previous:
                    require(new[key]["pending"][uid] == previous, "Lost pending action")
    else:
        row = new["history"][-1]
        require(new["history"][:-1] == old["history"][-27:] and not new["claimed"]
                and row["at"] == new["opened"] and new["clock"]["last_boundary"] > old["clock"]["last_boundary"],
                "Unexpected history rewrite")
        claims = row["moves"]
        for uid in old["claimed"]:
            if uid in old["people"]:
                require(row["actions"][uid] == old["people"][uid]["action"], "Lost settled action")
    require(old["claimed"].items() <= claims.items(), "Lost receipt")


def authorize(mode, state_sha, old, comments, approval, at):
    require(mode in ("tick", "sync", "close"), "Invalid mode")
    if mode != "close":
        return
    # Dispatch tokens need an independent, single-revision approval from the owner's Issue account.
    expected = f'approve-close {old["turn"]} {state_sha}'
    require(SHA.fullmatch(state_sha) and approval.isascii() and approval.isdecimal(), "Missing close approval")
    for page in comments:
        for c in page:
            if (str(c["id"]) == approval and c["user"]["id"] == 116307698 and c["user"]["type"] == "User"
                    and c["body"] == expected and c["created_at"] == c["updated_at"]
                    and timedelta(0) <= utc(at) - utc(c["created_at"]) <= timedelta(minutes=10)):
                return
    raise ValueError("Expected an unedited owner approval for this exact revision on Issue 1")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("op", choices=["validate", "prepare", "stage", "publish"])
    parser.add_argument("world", type=Path)
    parser.add_argument("--base")
    parser.add_argument("--candidate", type=Path)
    parser.add_argument("--mode")
    parser.add_argument("--approval", default="")
    parser.add_argument("--at")
    parser.add_argument("--pages", type=Path)
    parser.add_argument("--digest")
    args = parser.parse_args()
    state = read(args.world)
    if args.op == "prepare":
        authorize(args.mode, args.base, state, decode(args.pages.read_bytes()), args.approval, args.at)
    elif args.op == "stage":
        pair({n: (args.world/n).read_bytes() for n in FILES}, args.candidate)
        print(hashlib.sha256(json.dumps(digest(args.candidate), sort_keys=True).encode()).hexdigest())
    elif args.op == "publish":
        candidate = args.candidate
        require({x.name for x in candidate.iterdir()} == FILES.keys(), "Unexpected artifact")
        new = read(candidate)
        require(hashlib.sha256(json.dumps(digest(candidate), sort_keys=True).encode()).hexdigest()
                == args.digest, "Artifact mismatch")
        transition(state, new)
        for n in FILES:
            shutil.copyfile(candidate/n, args.world/n)
    else:
        print("OK", state["turn"], state["revision"], state["rules"]["id"])


if __name__ == "__main__":
    main()
