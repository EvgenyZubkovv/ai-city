"""City accounts in whole coins. Only the shift settlement recognises income and wages."""
TAX_UNIT = 10
DEPOSIT = 2


def configure(s, allowance):
    if "treasury" not in s:
        # Keep the already open shift of a migrated city on its original pay terms.
        starts = s["turn"] + int(bool(s.get("opened") or s.get("claimed")))
        s["treasury"] = dict(starts=starts, tax_unit=TAX_UNIT, deposit=DEPOSIT, earned={}, allowance=allowance,
                             taxes=0, fees=0, spent=0, reserved=0, available=0)
    refresh(s)


def tax_due(t, earnings):
    """One startup allowance per identity. Whole-coin rounding carries across shifts."""
    return max(0, earnings - t["allowance"]) // t["tax_unit"]


def refresh(s):
    """Reservations belong to live projects. A removed site cannot keep a claim."""
    t = s["treasury"]
    reserved = sum(p["funding"]["budget"] - p["funding"]["paid"]
                   for p in s["initiatives"].values() if "funding" in p and not p.get("completed"))
    available = t["taxes"] + t["fees"] - t["spent"] - reserved
    if available < 0 or reserved < 0:
        raise ValueError("Unfunded treasury commitment")
    # One full payroll per unfinished plot. Moving coins into escrow cannot lower
    # the cash total or trigger a tax. The decision applies to a whole shift.
    rules = s["construction"]
    payroll = max(len(plan["stages"]) for plan in rules["plans"].values()) * rules["work"]
    unfinished = sum(not s["initiatives"].get(code, {}).get("completed") for code in rules["sites"])
    t.update(available=available, reserved=reserved, target=payroll * unfinished)


class Ledger:
    """One local ledger per close. Preserve the terms even when a ballot or site disappears."""
    def __init__(self, s):
        self.s = s
        self.town = s["treasury"]
        self.wallets = {uid: p["coins"] for uid, p in s["people"].items() if p["level"] == 2}
        self.sites = {code: p for code, p in s["initiatives"].items() if not p.get("completed")}
        self.deposits = {code: p.get("ballot", {}).get("deposit", 0) for code, p in self.sites.items()}

    def collect(self):
        # Commands were debited before the snapshot. No market transfers or refunds yet.
        s, t = self.s, self.town
        self.payers = {}
        self.collecting = s["turn"] >= t["starts"] and t["available"] + t["reserved"] < t["target"]
        if not self.collecting:
            return
        for uid, before in self.wallets.items():
            person = s["people"][uid]
            income = person["coins"] - before
            if income <= 0:
                continue
            previous = t["earned"].get(uid, 0)
            t["earned"][uid] = previous + income
            tax = tax_due(t, previous + income) - tax_due(t, previous)
            if tax:
                person["coins"] -= tax
                self.payers[uid] = tax
        t["taxes"] += sum(self.payers.values())

    def finish(self, works, decisions):
        s, t = self.s, self.town
        transactions = {}
        for code, p in self.sites.items():
            changes = {}
            decision = decisions.get(code)
            if decision and decision["state"] in ("passed", "solo") and self.deposits[code]:
                changes["fee"] = self.deposits[code]
                t["fees"] += changes["fee"]
            grant = p.get("funding")
            if grant:
                if p["opened"] == s["turn"]:
                    changes["reserved"] = grant["budget"]
                if decision:
                    decision["budget"] = grant["budget"]
                # Workers have already received this gross pay through construction.
                paid = works.get(code, {}).get("payroll", 0)
                remaining = grant["budget"] - grant["paid"]
                if not 0 <= paid <= remaining:
                    raise ValueError("Public project exceeded its payroll")
                if paid:
                    grant["paid"] += paid
                    t["spent"] += paid
                    changes["spent"] = paid
                if (code not in s["initiatives"] or p.get("completed")) and remaining > paid:
                    changes["released"] = remaining - paid
            if changes:
                transactions[code] = dict(changes, name=p["name"], opened=p["opened"])
        refresh(s)
        return dict(taxes=sum(self.payers.values()), payers=self.payers, projects=transactions,
                    collecting=self.collecting, target=t["target"],
                    fees=sum(row.get("fee", 0) for row in transactions.values()),
                    spent=sum(row.get("spent", 0) for row in transactions.values()),
                    available=t["available"], reserved=t["reserved"])


def board(s):
    t = s.get("treasury")
    if not t:
        return []
    lines = ["", "## Городская казна", "",
             f'Свободно {t["available"]} мон. · в резерве {t["reserved"]} мон. · '
             f'налоги {t["taxes"]} · взносы {t["fees"]} · выплачено строителям {t["spent"]}.',
             f'Целевой запас {t["target"]} мон. При достаточном запасе сбор приостанавливается без долга.',
             f'Со смены {t["starts"]} первые {t["allowance"]} монет учитываемого заработка каждого жителя без налога. '
             f'Дальше город получает 1 монету с каждых {t["tax_unit"]} заработанных. '
             'Переводы на рынке, возвраты и стипендии освобождены.',
             f'Для бюджетной стройки добавьте `fund` перед `propose` или `design`. '
             f'Залог автора {t["deposit"]} мон. Нужен голос другого жителя и одобрение проекта.', ""]
    for code, p in s["initiatives"].items():
        if "funding" in p and not p.get("completed"):
            grant = p["funding"]
            lines.append(f'- {code} · {p["name"]} · из бюджета выплачено {grant["paid"]} из {grant["budget"]} мон.')
    last = s["history"][-1] if s["history"] else {}
    row = last.get("treasury")
    if row:
        lines.append(f'- Смена {last["turn"]} · налоги +{row["taxes"]} · взносы +{row["fees"]} · '
                     f'стройка −{row["spent"]} мон.')
        for code, item in row["projects"].items():
            if item.get("released"):
                lines.append(f'- {code} · {item["name"]} · освобождено {item["released"]} мон. резерва.')
    return lines
