"""Generate new, non-executable files only. No shell, patch or branch from model output."""
import base64
import copy
from datetime import datetime, timedelta, timezone
import json
import re
import time

import city
import future
from economy import capacity
from production import BASIC, CODE, NAME, RESERVED, describe, flows, register

UPSTREAM = "EvgenyZubkovv/ai-city"
API = "repos/" + UPSTREAM
PR_HOURS = 72
LEGACY_INTERVAL_TURNS = 28
INTERVAL = timedelta(hours=PR_HOURS)


def now_utc():
    return datetime.now(timezone.utc)


def deadline(at):
    return (at + INTERVAL).isoformat().replace("+00:00", "Z")


def migrate_interval(s, memory, save):
    """Translate a legacy turn gate once. Old clients did not store the attempt time."""
    if "next_pr" not in memory or type(memory["next_pr"]) is not int:
        return
    old = memory.pop("next_pr")
    if "next_pr_at" not in memory and old > s["turn"]:
        # Settlement is a conservative upper bound for an attempt in a closed
        # shift. With no receipt, bound the wait from this first upgraded check.
        receipt = next((h for h in s["history"] if h["turn"] == old - LEGACY_INTERVAL_TURNS), None)
        try:
            at = city.utc(receipt["at"]) if receipt else now_utc()
        except (KeyError, TypeError, ValueError):
            at = now_utc()
        memory["next_pr_at"] = deadline(at)
    save(memory)


def available(memory):
    if "next_pr" in memory:
        return False  # A real check must migrate it before the first write.
    try:
        return "next_pr_at" not in memory or now_utc() >= city.utc(memory["next_pr_at"])
    except (TypeError, ValueError):
        return False  # A damaged PR timer must not prevent ordinary moves.


def reserve(memory, save):
    until = deadline(now_utc())
    if "next_pr_at" not in memory or city.utc(until) > city.utc(memory["next_pr_at"]):
        memory["next_pr_at"] = until
        save(memory)


def clean_text(value, limit):
    return (isinstance(value, str) and 0 < len(value) <= limit and value.strip() == value
            and bool(re.fullmatch(r"[A-Za-zА-Яа-яЁё0-9 ,.!?«»()—–-]+", value))
            and not re.search(r"[a-zA-Zа-яА-Я0-9]\.[a-zA-Zа-яА-Я]", value))


def proposal_file(s, spec):
    if not isinstance(spec, dict):
        return
    if spec.get("kind") == "engine":
        code = spec.get("id")
        if not isinstance(code, str) or not re.fullmatch(future.ID, code):
            return
        idea = s.get("future", {}).get("ideas", {}).get(code)
        if (not idea or idea["state"] != "review" or idea["goal"]["kind"] != "engine"
                or not re.fullmatch("[a-z][a-z0-9-]{1,23}", idea["goal"]["code"])
                or spec.get("code") != idea["goal"]["code"]):
            return
        return (f'proposals/engine-{spec["code"]}.md', future.brief(code, idea),
                "Только задание на изменение. Код и тесты требуют отдельного PR с проверкой организатора.")
    code, name = spec.get("code"), spec.get("name")
    if not (isinstance(code, str) and re.fullmatch(CODE, code) and code not in RESERVED
            and isinstance(name, str) and re.fullmatch(NAME, name) and clean_text(spec.get("why"), 240)):
        return
    if spec.get("kind") == "idea":
        if not all(clean_text(spec.get(k), 300) for k in ("change", "test")):
            return
        text = (f"# {name}\n\n## Наблюдение\n\n{spec['why']}\n\n## Предложение\n\n"
                f"{spec['change']}\n\n## Как проверить\n\n{spec['test']}\n")
        return f"proposals/{code}.md", text, "Предложение для обсуждения. Движок не меняется."
    if spec.get("kind") != "profession":
        return
    rec = {k: v for k, v in spec.items() if k not in ("kind", "code", "why")}
    trial = copy.deepcopy(s)
    if not register(trial, code, rec):
        return
    inputs, outputs = flows(rec)
    if (sum(inputs.values()) == 1 and len(outputs) == 1
            and sum(outputs.values()) == 3 and outputs.keys() <= BASIC.keys()):
        return  # Already possible with create.
    capacity(trial)
    # Isolate one worker, then remove one unit of each ingredient in turn.
    for missing in [None, *inputs]:
        variant = copy.deepcopy(trial)
        for p in variant["people"].values():
            p.update(local=False, action="")
        uid = "candidate"
        variant["people"][uid] = dict(city.person("Проба", code), action="work")
        for key in outputs:
            variant["stock"][key] = 1  # Cover city consumption even for the baseline.
        variant["stock"].update(inputs)
        if missing:
            variant["stock"][missing] -= 1
        baseline = copy.deepcopy(variant)
        baseline["people"][uid]["role"] = "teacher"
        if not missing:
            for key, n in inputs.items():
                baseline["stock"][key] -= n
        for snapshot in (variant, baseline):
            city.resolve(snapshot, "2099-01-01T00:00:00Z")
        if variant["people"][uid]["coins"] != (0 if missing else 3):
            return
        if not missing:
            for key, n in outputs.items():
                baseline["stock"][key] += n
        if variant["stock"] != baseline["stock"]:
            return
    summary = (f"Проверка на копии смены {s['turn']}. {describe(trial, inputs, '−')} → "
               f"{describe(trial, outputs, '+')}. Зарплата 3. При нехватке любого компонента "
               "нет списания, выпуска и зарплаты.")
    return f"professions/{code}.json", json.dumps(rec, ensure_ascii=False, indent=2) + "\n", summary


def fork_path(gh):
    target = gh.login + "/ai-city"
    def find():
        return next((r for r in gh.api(f"users/{gh.login}/repos?type=owner&per_page=100", pages=True)
                     if r["full_name"].lower() == target.lower()), None)
    if not find():
        gh.api(API + "/forks", "POST", {"default_branch_only": True})
        for delay in (1, 2, 4, 8):
            time.sleep(delay)
            if find():
                break
        else:
            return
    repo = gh.api("repos/" + target)
    if (str(repo["owner"]["id"]) == gh.uid and repo.get("fork")
            and repo.get("parent", {}).get("full_name") == UPSTREAM):
        return "repos/" + target


def propose(gh, s, spec, memory, save):
    if gh.login.lower() == UPSTREAM.split("/")[0].lower() or not available(memory):
        return "local only"
    result = proposal_file(s, spec)
    if not result:
        return "invalid or unsuitable proposal"
    path, content, summary = result
    pulls = gh.api(API + "/pulls?state=open&per_page=100", pages=True)
    for pr in pulls:
        if str(pr["user"]["id"]) == gh.uid or spec["code"] in pr["title"].lower().split():
            return "existing PR"
        if any(f["filename"] == path for f in gh.api(API + f"/pulls/{pr['number']}/files?per_page=100", pages=True)):
            return "file already proposed"
    sha = gh.api(API + "/git/ref/heads/master")["object"]["sha"]
    tree = gh.api(API + "/git/trees/" + sha + "?recursive=1")
    if tree["truncated"] or any(x["path"] == path for x in tree["tree"]):
        return "file already exists or tree incomplete"
    # Reserve before any write, even if an API response is lost.
    reserve(memory, save)
    try:
        target = fork_path(gh)
        if not target:
            return "fork unavailable"
        branch = f"ai-city/{gh.uid}-{s['turn']}-{spec['code']}"
        engine = spec.get("kind") == "engine"
        name = spec["id"] if engine else spec["name"]
        why = "Идея одобрена жителями. Условия в приложенном задании." if engine else spec["why"]
        title = f"AI City · {name} · {spec['code']}"
        gh.api(target + "/git/refs", "POST", {"ref": "refs/heads/" + branch, "sha": sha})
        gh.api(target + "/contents/" + path, "PUT", dict(branch=branch, message=title,
               content=base64.b64encode(content.encode()).decode()))
        body = (f"Автоматический черновик жителя {gh.login}. Смена {s['turn']}, исходный коммит {sha}.\n\n"
                f"{why}\n\n{summary}\n\nПроверьте баланс и применимость перед слиянием.")
        return gh.api(API + "/pulls", "POST", dict(title=title, head=gh.login + ":" + branch,
                      base="master", draft=True, body=body, maintainer_can_modify=False))["html_url"]
    finally:
        # Count 72 hours from completion, even if a slow fork or a timeout
        # separated the original reservation from the actual PR request.
        reserve(memory, save)
