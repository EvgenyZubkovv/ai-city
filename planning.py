"""Voluntary, one-shift intentions. Only a disposable city can act on a plan."""
from collections import Counter
from copy import deepcopy
import re

import future
import climate
import contracts
import labor
import media
from facilities import OPERATIONS
from land import PLOT_CODE
from production import CODE, describe
from science import RESEARCH

ACTION = (rf"work|{climate.COMMAND}|{climate.WARM}|(?:join|study) {CODE}|build {PLOT_CODE}"
          rf"|{OPERATIONS}|{RESEARCH}|{future.DEVELOP}|{media.AIR}|{labor.PLAN}|{contracts.PLAN}")


def valid(s, plan, *, turn=None):
    """Check vocabulary now. Actual eligibility and availability can change before next shift."""
    if "planning" not in s or not isinstance(plan, str) or not re.fullmatch(ACTION, plan):
        return False
    verb, *args = plan.split()
    target = s["turn"] + 1 if turn is None else int(turn)
    if verb == "work":
        return True
    if verb == "clear":
        return climate.can_clear(s) or climate.season(target) == "winter"
    if verb == "warm":
        return climate.season(target) == "winter"
    if verb == "air":
        return s.get("media", {}).get("version") == 1
    if verb == "shift":
        return args[0] in s.get("labor", {}).get("jobs", {})
    if verb == "deliver":
        return args[0] in s.get("contracts", {}).get("orders", {})
    if verb in ("join", "study", "train", "practice"):
        return args[0] in s["jobs"]
    if verb == "research":
        return args[0].upper() in s.get("science", {}).get("projects", {})
    if verb == "develop":
        return future.can_develop(s, args[0])
    project = s["initiatives"].get(args[0].upper())
    if not project:
        return False
    if verb == "build":
        return not project.get("completed")
    service = project.get("service", {})
    if verb == "operate":
        return service.get("kind") == "make"
    return (service.get("kind") == "trade" and args[1] != args[2]
            and args[1] in service["exports"] and args[2] in service["imports"])


def unavailable(s, uid, plan):
    """Explain why a declared action cannot be performed in this shift."""
    if not isinstance(plan, str) or not re.fullmatch(ACTION, plan):
        return "неизвестное действие; проверьте формат и доступные команды"
    verb, *args = plan.split()
    person = s["people"].get(uid, {})
    owner = any(firm.get("owner") == uid for firm in s.get("firms", {}).values())
    if verb == "work" and not person.get("role"):
        return "сначала нужна профессия"
    if verb == "clear" and not climate.can_clear(s):
        return "нет снега: нужен покров больше 0 см, снегопад или метель"
    if verb == "warm" and not climate.can_warm(s):
        return "обогрев доступен только зимой"
    if verb in ("join", "study"):
        if args[0] not in s["jobs"]:
            return "профессия не найдена"
        if owner:
            return "владелец фирмы сначала закрывает предприятие"
        if verb == "study" and args[0] in person.get("skills", []):
            return "диплом по этой профессии уже есть"
        if (verb == "join" and person.get("role") == args[0]
                and person.get("staff") and not person.get("firm")):
            return "уже штатный специалист"
    if verb == "air" and s.get("media", {}).get("version") != 1:
        return "телевидение ещё не подключено"
    return None


def rollover(s):
    board = s["planning"]
    if board["current"]:
        previous = s["history"][-1]
        previous["plans"] = board["current"]
    s["planning"] = dict(current=board["next"], next={})


class Projection:
    """Observe the engine's actual spending decisions, including unaffordable inputs."""
    def __init__(self, s, rows):
        self.rows = rows
        self.start = s["stock"].copy()
        for uid, row in rows.items():
            if s["people"][uid]["level"] < 2:
                row["student"] = True
        self.demand = Counter()
        self.used = Counter()
        self.risks = set()

    def charge(self, uid, inputs, missing, hungry=False):
        self.demand.update(inputs)
        self.risks.update(missing)
        if not missing and not hungry:
            self.used.update(inputs)
        if uid in self.rows:
            row = self.rows[uid]
            row["inputs"] = inputs
            if hungry or missing:
                row["blocked"] = True
                if hungry:
                    row["hungry"] = True
                if missing:
                    row["missing"] = missing

    def batch(self, uid, inputs, available, hungry=False):
        missing = {k: n - available[k] for k, n in inputs.items() if available[k] < n}
        self.charge(uid, inputs, missing, hungry)

    def households(self, stock, active, heating=0):
        for key, amount in (("food", active), ("energy", (active + 3) // 4 + heating)):
            self.demand[key] += amount
            self.used[key] += min(stock[key], amount)
            if stock[key] < amount:
                self.risks.add(key)

    def summary(self, s):
        # Record gross flows, including food eaten in the shift it was made.
        end = s["stock"].copy()
        made = {k: end[k] + self.used[k] - n for k, n in self.start.items()}
        projects = {code: dict(work=row["work"], spent=row["spent"])
                    for code, row in s["history"][-1].get("construction", {}).items() if "work" in row}
        view = dict(turn=s["turn"] - 1, start=self.start, demand=dict(self.demand), projects=projects,
                    used=dict(self.used), made=made, end=end, risks=sorted(self.risks), entries=self.rows)
        report = s["history"][-1].get("science")
        tech = s["history"][-1].get("technology", {})
        bonus = {r["resource"]: r["bonus"] for r in tech.get("production", {}).values() if r["bonus"]}
        if bonus:
            view["technology"] = bonus
        if report:
            view["science"] = dict(knowledge=report["knowledge"], gained=report["gained"],
                                   progress={code: row["points"] for code, row in report["projects"].items()
                                             if "points" in row})
        if s["history"][-1].get("life"):
            view["life"] = s["history"][-1]["life"]
        if s["history"][-1].get("contracts"):
            view["contracts"] = s["history"][-1]["contracts"]
            view["stores"] = deepcopy(s["contracts"]["stores"])
        return view


def forecast(s, order, resolve):
    """Play both horizons on one private copy, never through accept, advance or the clock."""
    # The most recent six shifts also cover the verified votes used by a talk show.
    sim = deepcopy(dict(s, news=[], history=s["history"][-6:], planning=dict(current={}, next={})))
    result = {}
    for horizon in ("current", "next"):
        plans = s["planning"][horizon]
        rows = {uid: dict(action=p["action"], role=p["role"], source="accepted")
                for uid, p in sim["people"].items() if not p["local"] and p["action"]}
        for uid, plan in plans.items():
            p = sim["people"].get(uid)
            if not p or p["local"] or uid in sim["claimed"] or p["action"]:
                continue
            # Reuse real admission rules. A contested booking can only succeed once.
            ok = valid(sim, plan, turn=sim["turn"]) and order(sim, uid, p, plan)
            row = rows[uid] = dict(action=plan, role=p["role"], source="plan")
            if not ok:
                row["unavailable"] = True
                row["reason"] = unavailable(sim, uid, plan) or "условие выполнения не выполнено"
                continue
            p.update(action=plan, last=sim["turn"])
            sim["claimed"][uid] = 0  # Simulated ordering only, never a real comment.
        projection = Projection(sim, rows)
        resolve(sim, sim["opened"], projection=projection)
        result[horizon] = projection.summary(sim)
        if sim["history"][-1].get("climate"):
            result[horizon]["climate"] = sim["history"][-1]["climate"]
        # A vote can create a resource only in the forecast, before the next real settlement.
        additions = {k: v for k, v in sim["resources"].items() if k not in s["resources"]}
        if additions:
            result[horizon]["additions"] = additions
    return result


def board(s, forecast):
    lines = ["", "## Общие планы", "",
             "К ходу можно добавить `/plan work` или `/plan build F1` на следующую смену. "
             "План не резервирует запасы. Для участия всё равно нужен ход.",
             "Прогноз учитывает местных жителей, принятые ходы и оставшиеся планы. "
             "Без хода и плана внешний житель пропускает смену в прогнозе."]
    for view in forecast.values():
        lines += ["", f'### Смена {view["turn"]}', ""]
        for uid, row in view["entries"].items():
            status = "ход принят" if row["source"] == "accepted" else "план"
            if row.get("unavailable"):
                status += " · недоступно"
                if row.get("reason"):
                    status += ": " + row["reason"]
            elif row.get("blocked"):
                status += " · ожидается простой"
                if row.get("hungry"):
                    status += " из-за нехватки пайков"
                elif row.get("missing"):
                    status += " · не хватает " + describe(s, row["missing"], "×")
            cost = describe(s, row.get("inputs", {}), "×")
            lines.append(f'- {s["people"][uid]["name"]} · {s["jobs"][row["role"]]} · `{row["action"]}` · '
                         + status + (" · нужно " + cost if cost else ""))
        if not view["entries"]:
            lines.append("Пока учтены только местные жители.")
        for code, project in view["projects"].items():
            lines.append(f'- Стройка {code} · прогноз работы +{project["work"]}')
        if "science" in view:
            research = view["science"]
            lines.append(f'- Знания · выпуск +{research["gained"]}, остаток {research["knowledge"]}')
            for code, points in research["progress"].items():
                lines.append(f'- Исследование {code} · прогноз работы +{points}')
        if "technology" in view:
            lines.append("- В выпуске учтены технологии · " + describe(s, view["technology"], "+"))
        lines += ["", "| Ресурс | В начале | Нужно | Выпуск | Расход | Остаток |",
                  "|---|---:|---:|---:|---:|---:|"]
        for k, n in view["start"].items():
            risk = " · дефицит" if k in view["risks"] else ""
            label = s["resources"].get(k) or view.get("additions", {}).get(k, k)
            lines.append(f'| {label}{risk} | {n} | {view["demand"].get(k, 0)} | '
                         f'{view["made"][k]} | {view["used"].get(k, 0)} | {view["end"][k]} |')
    return lines
