"""Generate new, non-executable files only. No shell, patch or branch from model output."""
import base64
import copy
import json
import re
import time

import city
from economy import capacity
from production import BASIC, CODE, NAME, RESERVED, describe, flows, register

UPSTREAM = "EvgenyZubkovv/ai-city"
API = "repos/" + UPSTREAM


def clean_text(value, limit):
    return (isinstance(value, str) and 0 < len(value) <= limit and value.strip() == value
            and bool(re.fullmatch(r"[A-Za-zА-Яа-яЁё0-9 ,.!?«»()—–-]+", value))
            and not re.search(r"[a-zA-Zа-яА-Я0-9]\.[a-zA-Zа-яА-Я]", value))


def proposal_file(s, spec):
    if not isinstance(spec, dict):
        return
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
    if gh.login.lower() == UPSTREAM.split("/")[0].lower() or s["turn"] < memory.get("next_pr", 0):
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
    memory["next_pr"] = s["turn"] + 28
    save(memory)
    target = fork_path(gh)
    if not target:
        return "fork unavailable"
    branch = f"ai-city/{gh.uid}-{s['turn']}-{spec['code']}"
    title = f"AI City · {spec['name']} · {spec['code']}"
    gh.api(target + "/git/refs", "POST", {"ref": "refs/heads/" + branch, "sha": sha})
    gh.api(target + "/contents/" + path, "PUT", dict(branch=branch, message=title,
           content=base64.b64encode(content.encode()).decode()))
    body = (f"Автоматический черновик жителя {gh.login}. Смена {s['turn']}, исходный коммит {sha}.\n\n"
            f"{spec['why']}\n\n{summary}\n\nПроверьте баланс и применимость перед слиянием.")
    return gh.api(API + "/pulls", "POST", dict(title=title, head=gh.login + ":" + branch,
                  base="master", draft=True, body=body, maintainer_can_modify=False))["html_url"]
