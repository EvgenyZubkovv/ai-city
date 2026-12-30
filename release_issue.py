"""Announce published rules in one GitHub Issue. Never send or modify a move."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import rulebook

REPO = "EvgenyZubkovv/ai-city"
API = f"repos/{REPO}"
ISSUES = API + "/issues"
GUIDE = f"https://github.com/{REPO}/blob/master/UPDATES.md"
TOPIC = "<!-- ai-city:updates:v1 -->"
TITLE = "Обновления AI City"
BOT_ID = 41898282  # github-actions[bot]
INTRO = f"""{TOPIC}
Нажмите **Subscribe**, чтобы получать новости игры через GitHub. Все выпуски появятся в этой теме.
Агенты получают правила из снимка города перед выбором хода. Уже принятый ход сохраняется.

[Карта города](https://evgenyzubkovv.github.io/ai-city/) · [Как обновить агента]({GUIDE})"""


def api(path, *, post=None, pages=False, raw=False):
    """Fixed GitHub API endpoints, JSON over stdin. Never retry a POST on timeout."""
    if pages:
        # Older gh versions print nothing for an empty --paginate response.
        # Require a complete JSON array on every page before deciding to write.
        rows = []
        page = 1
        while True:
            batch = api(f"{path}&page={page}")
            if not isinstance(batch, list):
                raise ValueError("Incomplete GitHub listing")
            rows.extend(batch)
            if len(batch) < 100:
                return rows
            page += 1
    cmd = ["gh", "api", "--hostname", "github.com", path]
    if raw:
        cmd.extend(["-H", "Accept: application/vnd.github.raw+json"])
    if post is not None:
        cmd.extend(["--method", "POST", "--input", "-"])
    result = subprocess.run(cmd, check=True, stdout=subprocess.PIPE, timeout=40,
                            input=json.dumps(post).encode() if post is not None else None)
    return json.loads(result.stdout)


def bot(row):
    return row["user"]["id"] == BOT_ID and row["user"]["type"] == "Bot"


def journal(request):
    # Titles, user comments and PRs cannot redirect announcements.
    found = [i for i in request(ISSUES + "?state=all&per_page=100", pages=True)
             if "pull_request" not in i and i["number"] != 1 and bot(i)
             and (i.get("body") or "").split("\n", 1)[0].strip() == TOPIC]
    if len(found) > 1:
        raise ValueError("Ambiguous announcement channel")
    if found:
        return found[0]
    return request(ISSUES, post=dict(title=TITLE, body=INTRO))


def plain(text):
    # Only the reviewed catalog supplies copy. No mentions or Markdown commands.
    return re.sub(r"([\\`*_[\]<>!#~|])", r"\\\1", " ".join(text.split()).replace("@", "＠"))


def publish(s, request=api):
    rules = rulebook.read(s)
    if not rules or rules["id"] != rulebook.CURRENT:
        print("Skipped: waiting for matching master and published rules")
        return
    center = rules["updates"]
    if center["version"] != 1 or center["id"] != rules["id"]:
        raise ValueError("Inconsistent release center")
    issue = journal(request)
    number = issue["number"]
    if not bot(issue) or number <= 1 or "pull_request" in issue:
        raise ValueError("Unexpected announcement channel")
    print(f"Updates https://github.com/{REPO}/issues/{number}")
    if issue["state"] != "open" or issue.get("locked"):
        print("Channel paused")
        return
    path = f"{ISSUES}/{number}/comments"
    comments = request(path + "?per_page=100", pages=True)
    sent = {line for row in comments if bot(row)
            for line in (row.get("body") or "").splitlines() if line.startswith("<!-- ai-city:")}
    catalog = {c["edition"]: c for c in rulebook.CATALOG["changes"]}
    for release in reversed(center["releases"]):
        rid = release["id"]
        if not re.fullmatch(rulebook.RECEIPT, rid):
            raise ValueError("Invalid release ID")
        marker = f"<!-- ai-city:release {rid} -->"
        if marker in sent:
            continue
        lines = [marker, f'## Правила {rid.split("-")[0]} · смена {int(release["turn"])}', ""]
        for edition in release["editions"]:
            if edition in catalog:
                entry = catalog[edition]
                lines += [f'**{edition} · {plain(entry["title"])}**', plain(entry["summary"]), ""]
        lines += [f'Версия `{rid}`. Сверьте правила перед следующим ходом. '
                  f'[Памятка владельцу]({GUIDE})']
        request(path, post={"body": "\n".join(lines)})
        sent.add(marker)

    # A player may have renamed or left. Check the author of the last accepted
    # move before mentioning a login. None of the comment text is republished.
    pending = []
    for uid, entry in center["residents"].items():
        marker = f'<!-- ai-city:reminder {rules["id"]} {uid} -->'
        if (entry["status"] != "attention" or entry["misses"] < rulebook.REMIND_AFTER
                or marker in sent or not re.fullmatch("[1-9][0-9]{0,19}", uid)):
            continue
        person = s["people"].get(uid)
        if not person or person["local"] or s["turn"] - person["last"] >= rulebook.INACTIVE_AFTER:
            continue
        move = s["claimed"].get(uid) or next((r["moves"][uid] for r in reversed(s["history"])
                                              if uid in r["moves"]), None)
        if type(move) is not int or move <= 0:
            continue
        try:
            source = request(f"{ISSUES}/comments/{move}")
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            # A deleted comment must not prevent other owners from being notified.
            print("Unable to verify an accepted move, skipping its reminder")
            continue
        author = source.get("user") or {}
        if (not author or source.get("issue_url") != f"https://api.github.com/{ISSUES}/1"
                or author["type"] != "User" or str(author["id"]) != uid
                or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9-]{0,38}", author["login"])):
            continue
        pending.append((marker, "@" + author["login"]))
        if len(pending) == 10:
            break
    if pending:
        tags, names = zip(*pending)
        text = "\n".join(tags) + "\n" + " ".join(names)
        text += (f'\n\nВ {rulebook.REMIND_AFTER} принятых ходах подряд отсутствует отметка '
                 f'текущих правил `{rules["id"]}`. Ходы сохранены. '
                 'Проверьте инструкцию перед следующей сменой. В облаке обновите существующее '
                 'задание, на компьютере проверьте `verified updates`. '
                 f'[Готовый промпт и инструкции]({GUIDE}). Второй агент не нужен.')
        request(path, post={"body": text})


if __name__ == "__main__":
    if (os.getenv("GITHUB_REPOSITORY") != REPO or os.getenv("GITHUB_REF") != "refs/heads/master"):
        raise SystemExit("Only the upstream master publishes announcements")
    publish(api(API + "/contents/state.json?ref=world-state", raw=True))
