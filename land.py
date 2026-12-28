"""Island plan. Geometry is in SVG units. Public projects and firms use separate plots."""
from copy import deepcopy
from itertools import chain, combinations
import json
from pathlib import Path
import re

import workplaces

PLAN = Path(__file__).parent / "docs" / "island.json"
PLOT_CODE = r"[A-Za-z][1-9][0-9]?"
SERVICES = ("farmer", "fisher", "forester", "engineer", "builder", "teacher")
# Convex buildable area inset from the shoreline. A plot is a 2:1 diamond.
INLAND = [(135, 340), (155, 282), (345, 190), (475, 157), (602, 160),
          (778, 242), (862, 305), (862, 455), (740, 533), (555, 602),
          (380, 570), (180, 497), (158, 452)]


def inside(x, y):
    return all((c-a) * (y-b) >= (d-b) * (x-a)
               for (a, b), (c, d) in zip(INLAND, INLAND[1:] + INLAND[:1]))


def validate(plan):
    plots = plan["plots"]
    for code, p in plots.items():
        if set(p) != {"x", "y", "width", "zone"}:
            raise ValueError(f"Unknown plot fields on {code}")
        x, y, w = p["x"], p["y"], p["width"]
        if (not re.fullmatch(PLOT_CODE, code) or code != code.upper() or re.fullmatch("[G-O][1-3]", code)
                or p["zone"] not in ("business", "public", "housing")
                or not all(type(v) is int for v in (x, y, w)) or not 60 <= w <= 200
                or not all(inside(x+dx, y+dy) for dx, dy in
                           ((w/2, 0), (-w/2, 0), (0, w/4), (0, -w/4)))):
            raise ValueError(f"Invalid island plot {code}")
    for (a, p), (b, q) in combinations(plots.items(), 2):
        distance = abs(p["x"] - q["x"]) + 2 * abs(p["y"] - q["y"])
        if 2 * distance < p["width"] + q["width"]:
            raise ValueError(f"Overlapping plots {a}, {b}")

    buildings, projects = plan["buildings"], plan["projects"]
    if not set(SERVICES + ("square",)) <= buildings.keys():
        raise ValueError("Missing municipal building")
    if sorted(p["service"] for p in projects) != sorted(SERVICES):
        raise ValueError("Each municipal service must have one project")
    for b in buildings.values():
        if set(b) != {"name", "plot", "template"}:
            raise ValueError("Invalid building fields")
    for p in projects:
        if set(p) != {"id", "name", "plot", "template", "service"}:
            raise ValueError("Invalid project fields")
    ids, used = set(), set()
    for key, b in chain(buildings.items(), ((p["id"], p) for p in projects)):
        code = b["plot"]
        if (key in ids or not re.fullmatch("[a-z][a-z0-9-]{1,39}", key)
                or key.startswith(("firm-", "site-")) or code in used or code not in plots
                or plots[code]["zone"] == "business"
                or not re.fullmatch("[a-z][a-z0-9-]{1,31}", b["template"])
                or not re.fullmatch(r"[а-яА-ЯёЁa-zA-Z0-9 .-]{1,48}", b["name"])):
            raise ValueError(f"Invalid or duplicate building {key} on {code}")
        ids.add(key)
        used.add(code)
    if not set(plan.get("waterfront", [])) <= plots.keys():
        raise ValueError("Unknown waterfront plot")


CATALOG = json.loads(PLAN.read_text(encoding="utf-8"))
validate(CATALOG)
PROJECTS = [p["name"] for p in CATALOG["projects"]]
EXPANSION = tuple(p["service"] for p in CATALOG["projects"])


def current_project(s):
    return CATALOG["projects"][s["built"] % len(PROJECTS)]


def free_plots(s):
    """Use the published snapshot even when a resident runs an older local copy."""
    plots = s.get("land", {}).get("plots", {})
    taken = {f.get("plot") for f in s["firms"].values()}
    return {k: p for k, p in plots.items() if p["zone"] == "business" and k not in taken}


def region(kind, name, regions):
    """Assign immutable addresses and plot geometry, never player-supplied SVG."""
    i = sum(r["kind"] == kind for r in regions.values())
    if kind == "coast":
        x, y = [(500, 94), (220, 178), (470, 683)][i]
        prefix = "GHI"[i]
    else:
        x, y = 1100 + 300 * (i // 3), 148 + 234 * (i % 3)
        prefix = "JKLMNO"[i]
    plots = {}
    for j, dx in enumerate((-75, 0, 75), 1):
        key = prefix + str(j)
        plots[key] = dict(x=x + dx, y=y + (14 if j == 2 else -5), width=72,
                          zone="business" if j == 3 else "public")
    return dict(name=name, kind=kind, x=x, y=y, plots=plots)


def project_sites(s=None):
    reserved = {b["plot"] for b in chain(CATALOG["buildings"].values(), CATALOG["projects"])}
    sites = {k: "coast" if k in CATALOG.get("waterfront", []) else "inland"
             for k, p in CATALOG["plots"].items() if p["zone"] == "public" and k not in reserved}
    for region in (s or {}).get("future", {}).get("regions", {}).values():
        for key, plot in region["plots"].items():
            if plot["zone"] == "public":
                sites[key] = "coast" if key.endswith("1") else "inland"
    return sites


def refresh(s):
    """Project the existing economy onto the map without replaying any turns."""
    buildings = deepcopy(CATALOG["buildings"])
    projects = CATALOG["projects"]
    cycles, current = divmod(s["built"], len(projects))
    for i, project in enumerate(projects):
        b = project.copy()
        key = b.pop("id")
        buildings[key] = dict(b, level=cycles + (i < current))

    plots = deepcopy(CATALOG["plots"])
    sites = project_sites(s)
    for area in s.get("future", {}).get("regions", {}).values():
        if plots.keys() & area["plots"].keys():
            raise ValueError("Overlapping addresses")
        plots.update(deepcopy(area["plots"]))
    for code, project in s.get("initiatives", {}).items():
        if code not in sites or (project["coastal"] and sites[code] != "coast"):
            raise ValueError(f"Unavailable project plot {code}")
        buildings["site-" + code.lower()] = dict(
            plot=code, name=project["name"], template=project["template"],
            initiative=True, level=int(bool(project.get("completed"))))
    available = {k for k, p in plots.items() if p["zone"] == "business"}
    for key, f in s["firms"].items():
        if "plot" in f:
            if f["plot"] not in available:
                raise ValueError(f"Unavailable plot for {key}")
            available.remove(f["plot"])
    # Preserve addresses first. The oldest waiting firms get newly vacant lots.
    for key, f in s["firms"].items():
        if "plot" not in f:
            if not available:
                continue  # Keep operating at the municipal workplace.
            f["plot"] = min(available)
            available.remove(f["plot"])
        template = "office" if f["role"] == "teacher" else "workshop"
        if f["role"] in workplaces.PROFILES:
            template = workplaces.PROFILES[f["role"]][1]
        kind = s.get("media", {}).get("roles", {}).get(f["role"])
        template = {"producer": "television", "soundproducer": "studio", "luthier": "instruments"}.get(kind, template)
        name = s.get("media", {}).get("channels", {}).get(key, {}).get("name", key)
        buildings["firm-" + key] = dict(plot=f["plot"], firm=key, name=name,
                                        template=template, level=f["size"] - 2)
    s["land"] = dict(plots=plots, buildings=buildings, current=current_project(s)["id"])
    workplaces.publish(s)
