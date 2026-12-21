"""Verify the frozen historical population using the existing Sürie reader."""

import csv
import os
from collections import Counter
from fractions import Fraction
from itertools import combinations

from .design import (
    GRID,
    ROOT,
    check,
    digest,
    factors,
    filehash,
    instance,
    read,
    sha,
)
from .originality import credits, distance, index
from .parse import assess
from .solver import builder_hash, verify

AUDIT = ROOT / "reports/trigeiro-audit"
MODEL_HASH = "2cda0b557de40ec52678e30a54f5476ec1e7635d21635168b3610b61aa541e56"


def rows(name):
    with (AUDIT / f"{name}.csv").open() as f:
        return list(csv.DictReader(f))


def verify_tree(root, paths):
    found = {
        f"{p.parent.name}/{p.name}"
        for parent in root.glob("test*")
        for p in parent.iterdir()
    }
    check(found == set(paths), "PRN membership mismatch")
    for p, h in paths.items():
        check(filehash(root / p) == h, "Changed PRN " + p)


def load(regression=True):
    from audits.trigeiro import source as src

    check(builder_hash() == MODEL_HASH, "Review changed model")
    check(
        digest(
            {
                p.name: filehash(p)
                for p in sorted(AUDIT.glob("*"))
                if p.suffix in (".csv", ".sha256", ".json")
            }
        )
        == ANCHOR,
        "Changed audit",
    )
    hashes = {
        k: h
        for h, k in (
            line.split("  ", 1)
            for line in (AUDIT / "sources.sha256").read_text().splitlines()
        )
    }
    paths = {k[5:]: v for k, v in hashes.items() if k.startswith("data/")}
    roots = [
        r
        for r in dict.fromkeys([src.DATA, ROOT / "data", ROOT / "data/raw/trigeiro"])
        if any(r.glob("test*"))
    ]
    check(roots and len(paths) == 8261, "Historical inputs missing")
    if os.getenv("TTM_DATA"):
        check(src.DATA in roots, "Bad TTM_DATA")
    for root in roots:
        verify_tree(root, paths)
    for k, h in hashes.items():
        if k.startswith("testdata/"):
            check(filehash(src.BASE / k[9:]) == h, "Conversion source mismatch")
    mp = src.mapping()
    ids = src.design(mp)
    check(
        len(mp) == 751
        and read(AUDIT / "x_index.json") == {v: k for k, v in ids.items()},
        "Published mapping mismatch",
    )
    catalog = {r["configuration"]: r for r in rows("configuration_catalogue")}
    eligible = {
        r["configuration"]
        for r in rows("eligibility_report")
        if r["eligible"] == "True"
    }
    check(set(GRID) == set(catalog) == eligible, "Cohort mismatch")
    evidence = {r["ttm"]: r for r in rows("feasibility_results")}
    frame = {}
    proofs = {}
    counts = Counter()
    caps = set()
    original = src.DATA
    try:
        src.DATA = roots[0]
        for g in GRID:
            f = factors(g)
            r = catalog[g]
            group = []
            check(
                float(r["constant_capacity"]) == f["capacity"] and r["verified"] == "5",
                "Catalogue",
            )
            for letter in "abcde":
                x = g + letter
                folder = r[letter]
                check(ids[folder] == x, "Historical ID mismatch")
                a, end, ot = src.case(folder)
                flags, parsed, _ = assess(g, instance(a))
                check(
                    flags["structure_ok"] and flags["spec_ok"] and not any(end),
                    "Historical domain " + x,
                )
                group.append(parsed)
                caps.add(a["capacity"][0])
                entry = evidence[x]
                stage = entry["stage"]
                check(
                    stage in ("extended", "plans") and entry["folder"] == folder,
                    "Bad checkpoint",
                )
                p = AUDIT / stage / (x + ".json")
                record = read(p)
                check(
                    record["key"] == entry["key"]
                    and record["ttm"] == x
                    and record["status"] == entry["status"]
                    and record["plan_verified"]
                    and record["incumbent"] == float(entry["incumbent"]),
                    "Audit record",
                )
                check(
                    record["key"]
                    == sha(
                        src.compact(
                            [
                                dict(
                                    parameters=record_settings(stage),
                                    gurobi=[14, 0, 0],
                                    model_sha256=MODEL_HASH,
                                ),
                                a,
                                end,
                                ot,
                                x,
                                folder,
                            ]
                        )
                    ),
                    "Input digest",
                )
                verify(
                    parsed,
                    record["plan"],
                    record["incumbent"],
                    record["bound"],
                    entry["status"] == "optimal",
                )
                if x == "X11117a":
                    check(record["incumbent"] == 8375.8, "Linked-lot evidence")
                proofs[x] = filehash(p)
                counts[entry["status"]] += 1
                counts[stage] += 1
            frame[g] = group
    finally:
        src.DATA = original
    lookup = index(a for group in frame.values() for a in group)
    check(
        len(caps) == 54
        and len(lookup["physical"]) == len(lookup["permuted_demand"]) == 540,
        "Frame uniqueness",
    )
    check(
        counts
        == {"optimal": 171, "feasible_unproven": 369, "extended": 9, "plans": 531},
        "Historical evidence",
    )
    info = dict(
        audit=ANCHOR,
        proofs=digest(proofs),
        source_kind="flat" if roots[0] == ROOT / "data" else "nested or override",
        checked_trees=len(roots),
        folders=len(mp),
        prns=len(paths),
        selected_prns=len(ids) * 11,
        groups=len(frame),
        records=len(ids),
        capacities=len(caps),
        evidence=counts,
        model_function=MODEL_HASH,
    )
    check(
        info["proofs"]
        == "d8ef6e35692da1ff9da1dddeb59431116682178eac804006a1ffc8f670fffce0",
        "Changed historical plans",
    )
    if regression:
        tied = nearest = pairs = 0
        for group in frame.values():
            ds = [[] for _ in group]
            for i, j in combinations(range(5), 2):
                v = distance(group[i]["demand"], group[j]["demand"])
                for k in (i, j):
                    ds[k].append(Fraction(v["d"]))
                tied += v["assignment_tied"]
                pairs += 1
            nearest += sum(credits(v)["ties"] > 1 for v in ds)
        check((pairs, tied, nearest) == (1080, 85, 0), "Historical distances")
        info.update(
            pairs=pairs,
            assignment_ties=tied,
            nearest_ties=nearest,
            enumerated_credit=0.25,
        )
    return frame, info


def record_settings(stage):
    return read(AUDIT / "settings.json")[
        "extended" if stage == "extended" else "parameters"
    ]


ANCHOR = "33b1111e6405f0c8f7bd9c4c8b10f751d9219720e47d9f67921cec9340836eaa"
