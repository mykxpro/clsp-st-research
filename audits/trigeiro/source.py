"""Read the unmodified Sürie data archive, map IDs and validate the on-disk PRNs."""

import csv
import hashlib
import json
import os
import re
import tarfile
from collections import Counter
from decimal import Decimal
from itertools import product
from pathlib import Path

from clsp.instances import validate_instance

ROOT = Path(__file__).resolve().parents[2]
BASE = Path(os.getenv("TTM_SOURCE", Path.home() / "Desktop/testdata"))
DATA = Path(os.getenv("TTM_DATA", ROOT / "data"))
OUT = Path(os.getenv("TTM_OUTPUT", ROOT / "reports/trigeiro-audit"))
FILES = [
    "index",
    "kapaz",
    "l0",
    "lt",
    "lagkost",
    "p-bedarf",
    "prodkoef",
    "ruestk",
    "ruestz",
    "direkt-b",
    "ueber-ks",
]


def sha(b):
    return hashlib.sha256(b).hexdigest()


def compact(x):
    return json.dumps(x, separators=(",", ":"), sort_keys=True, allow_nan=False)


def dump(path, x):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(x, indent=2, allow_nan=False) + "\n")
    tmp.replace(path)


def table(file, rows):
    rows = list(rows)
    with (OUT / (file + ".csv")).open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(
            stream, fieldnames=list(dict.fromkeys(k for row in rows for k in row))
        )
        writer.writeheader()
        for row in rows:
            writer.writerow(
                {
                    k: compact(v) if isinstance(v, (list, dict, tuple)) else v
                    for k, v in row.items()
                }
            )


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def mapping():
    text = (BASE / "conv_ttm_new.txt").read_text(encoding="ascii")
    pairs = re.findall(r"TTM:\s*(\S+)\s+New format:\s*(\d+)", text)
    mp = {f"test{int(v):04}": k for k, v in pairs}
    require(
        len(mp) == len(pairs) == len(set(mp.values())) == text.count("TTM:"),
        "mapping collision or gap",
    )
    return mp


def design(mp):
    ids = {k: v for k, v in mp.items() if v.startswith("X")}
    require(set(ids) == {f"test{i:04}" for i in range(401, 941)}, "X coverage")
    expected = {
        "X" + "".join(p) for p in product("123", "12", "124", "12", "789", "abcde")
    }
    require(
        set(ids.values()) == expected and len(ids) == len(expected),
        "factorial membership",
    )
    return ids


def factors(x):
    return {
        "configuration": x[:-1],
        "rep": x[-1],
        "products": int(x[1]) * 10,
        "variability": ["low", "high"][int(x[2]) - 1],
        "tbo": int(x[3]),
        "setup_level": ["low", "high"][int(x[4]) - 1],
        "target_pct": int(x[5]) * 10 + 5,
    }


def parse(b):
    s = b.decode("ascii").removesuffix("\x1a").strip(" \r\n\t")
    if not s:
        return [], Counter()
    precision = Counter()
    rows = []
    for line in s.splitlines():
        row = []
        for token in line.split(","):
            token = token.strip()
            require(
                re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", token),
                f"invalid numeric field {token!r}",
            )
            places = len(token.partition(".")[2])
            require(places <= 2, "unexpected precision")
            precision[places] += 1
            v = Decimal(token)
            row.append(int(v) if v == int(v) else float(v))
        rows.append(row)
    return rows, precision


def case(folder, meta=None):
    raw = {
        p.stem.lower(): p
        for p in (DATA / folder).iterdir()
        if p.suffix.lower() == ".prn"
    }
    require(
        set(raw) == set(FILES) and len(list((DATA / folder).iterdir())) == 11, folder
    )
    z = {}
    for name, p in sorted(raw.items()):
        b = p.read_bytes()
        rows, precision = parse(b)
        z[name] = rows
        if meta is not None:
            meta.append(
                {
                    "folder": folder,
                    "filename": p.name,
                    "sha256": sha(b),
                    "bytes": len(b),
                    "ascii": True,
                    "dos_eof": b.endswith(b"\x1a"),
                    "crlf": b.count(b"\r\n"),
                    "rows": len(rows),
                    "columns": len(rows[0]) if rows else 0,
                    "integers": precision[0],
                    "one_decimal": precision[1],
                    "two_decimals": precision[2],
                }
            )
    n, t, m = z["index"][0]
    require(all(type(v) == int and v > 0 for v in (n, t, m)) and m == 1, folder)
    shapes = {
        "index": (1, 3),
        "kapaz": (m, t),
        "l0": (1, n),
        "lt": (1, n),
        "lagkost": (1, n),
        "prodkoef": (n, 3),
        "ruestk": (n, 1),
        "ruestz": (n, 3),
    }
    shapes.update({"p-bedarf": (n, t), "direkt-b": (0, 3), "ueber-ks": (1, 1)})
    for k, (rows, cols) in shapes.items():
        require(len(z[k]) == rows and all(len(r) == cols for r in z[k]), folder + k)

    def vector(k):
        v = sorted(z[k])
        require([r[:2] for r in v] == [[1, i + 1] for i in range(n)], folder + k)
        return [r[2] for r in v]

    a = {
        "num_products": n,
        "num_periods": t,
        "capacity": z["kapaz"][0],
        "demand": z["p-bedarf"],
        "production_time": vector("prodkoef"),
        "setup_time": vector("ruestz"),
        "setup_cost": [r[0] for r in z["ruestk"]],
        "holding_cost": z["lagkost"][0],
        "initial_inventory": z["l0"][0],
    }
    validate_instance(a)
    return a, z["lt"][0], z["ueber-ks"][0][0]


def inventory():
    import xlrd

    OUT.mkdir(parents=True, exist_ok=True)
    mp = mapping()
    ids = design(mp)
    require(set(mp) == {p.name for p in DATA.glob("test*")}, "folder mismatch")
    with tarfile.open(BASE / "data.tar.bz2", "r:bz2") as archive:
        original = {
            m.name: sha(archive.extractfile(m).read()) for m in archive if m.isfile()
        }
    sheet = xlrd.open_workbook(str(BASE / "sol.xls")).sheet_by_index(0)
    legacy = {}
    for i in range(sheet.nrows):
        index, best, lower = sheet.row_values(i)
        if isinstance(index, float):
            require(
                index.is_integer() and int(index) not in legacy,
                "ambiguous solution row",
            )
            legacy[int(index)] = (best, lower)
    inv = []
    meta = []
    allx = {}
    for folder, x in sorted(mp.items()):
        a, end, ot = case(folder, meta)
        n = a["num_products"]
        item = {
            "folder": folder,
            "ttm": x,
            "phase_iii": folder in ids,
            "n": n,
            "t": a["num_periods"],
            "m": 1,
            "prns": 11,
            "checksum": sha(compact([a, end, ot]).encode()),
            "terminal_sum": sum(end),
            "overtime_cost": ot,
        }
        if folder in ids:
            require(
                n == factors(x)["products"]
                and a["num_periods"] == 20
                and not any(end + a["initial_inventory"])
                and ot == 10000
                and min(a["holding_cost"]) > 0
                and min(a["setup_cost"]) > 0
                and min(map(sum, a["demand"])) > 0
                and min(a["capacity"]) > 0,
                x,
            )
            allx[x] = folder
            item.update(
                **factors(x),
                clspl_best=legacy[int(folder[4:])][0],
                clspl_lower=legacy[int(folder[4:])][1],
            )
        inv.append(item)
    scanned = {r["folder"] + "/" + r["filename"]: r["sha256"] for r in meta}
    require(scanned == original, "archive mismatch")
    ct = Counter(scanned.values())
    for r in meta:
        r.update(
            same_bytes_count=ct[r["sha256"]],
            archive_match=True,
            ttm=mp[r["folder"]],
            phase_iii=r["folder"] in ids,
        )
    table("prn_checks", meta)
    table("instance_inventory", inv)
    hashes = {"data/" + k: v for k, v in scanned.items()}
    for file in (
        "conv_ttm_new.txt",
        "TI_CLSPL_Description.pdf",
        "sol.xls",
        "data.tar.bz2",
    ):
        hashes["testdata/" + file] = sha((BASE / file).read_bytes())
    (OUT / "sources.sha256").write_text(
        "".join(f"{h}  {k}\n" for k, h in sorted(hashes.items()))
    )
    dump(OUT / "x_index.json", allx)
    print(len(inv), len(meta), len(allx), len(ct))


if __name__ == "__main__":
    inventory()
