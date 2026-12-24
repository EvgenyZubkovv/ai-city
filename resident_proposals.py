"""Generate new, non-executable files only. No shell, patch or branch from model output."""
import base64
import copy
import json
import re
import time

import city
from economy import CODE, NAME, RESERVED, capacity, register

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
    rec = {k: spec.get(k) for k in ("name", "input", "output", "amount", "site")}
    if not all(isinstance(rec[k], str) for k in ("input", "output", "site")) or rec["amount"] == 3:
        return
    trial = copy.deepcopy(s)
    if not register(trial, code, rec):
        return
    capacity(trial)
    # Compare identical turns with and without raw material, including salary.
    for available in (0, 1):
        variant = copy.deepcopy(trial)
        uid = "candidate"
        variant["people"][uid] = city.person("Проба", code)
        variant["stock"][rec["output"]] += len(variant["people"])
        variant["stock"][rec["input"]] = available
        for key, p in variant["people"].items():
            if key != uid:
                p.update(local=False, action="")
        variant["people"][uid]["action"] = "work"
        baseline = copy.deepcopy(variant)
        # Keep the same food and energy demand without producing goods.
        baseline["people"][uid]["role"] = "teacher"
        for snapshot in (variant, baseline):
            city.resolve(snapshot, "2099-01-01T00:00:00Z")
        if (variant["people"][uid]["coins"] != 3 * available or
                variant["stock"][rec["output"]] - baseline["stock"][rec["output"]] != rec["amount"] * available):
            return
    summary = (f"Проверка на копии смены {s['turn']}. При одной единице {rec['input']} "
               f"выпуск составил {rec['amount']} {rec['output']}, зарплата 3. Без сырья оба равны нулю.")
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
