"""Read the unmodified single-machine Sürie test0330 data for a CLSP-ST cross-check."""

import json
from pathlib import Path

from clsp.instances import input_digest, validate_instance

from .solver import solve


def load_g30(folder):
    folder = Path(folder)
    if folder.name != "test0330":
        raise ValueError("Expected test0330")

    def matrix(name):
        text = (folder / name).read_text(encoding="ascii").strip("\r\n\x1a ")
        return [[float(x) for x in line.split(",")] for line in text.splitlines() if line.strip()]

    def vector(name):
        return [v for row in matrix(name) for v in row]

    def integers(name):
        vals = vector(name)
        if any(not v.is_integer() for v in vals):
            raise ValueError(name)
        return list(map(int, vals))

    def machine(name):
        rows = matrix(name)
        if [r[:2] for r in rows] != [[1, i] for i in range(1, 7)]:
            raise ValueError(name)
        return [r[2] for r in rows]

    if (
        integers("index.prn") != [6, 15, 1]
        or matrix("direkt-b.prn")
        or any(integers("lt.prn") + integers("l0.prn"))
    ):
        raise ValueError("Unexpected problem variant")
    demand = matrix("p-bedarf.prn")
    if any(not q.is_integer() for row in demand for q in row):
        raise ValueError("Fractional demand")
    a = {
        "num_products": 6,
        "num_periods": 15,
        "demand": [list(map(int, row)) for row in demand],
        "capacity": integers("kapaz.prn"),
        "initial_inventory": integers("l0.prn"),
        "production_time": machine("prodkoef.prn"),
        "setup_time": machine("ruestz.prn"),
        "setup_cost": vector("ruestk.prn"),
        "holding_cost": vector("lagkost.prn"),
    }
    validate_instance(a)
    return a, vector("UEBER-KS.PRN")


if __name__ == "__main__":
    import sys
    from tempfile import TemporaryDirectory

    a, ot = load_g30(sys.argv[1])
    with TemporaryDirectory() as tmp:
        result = solve(a, tmp)
    print(
        json.dumps(
            dict(
                digest=input_digest(a),
                excluded_overtime_cost=ot,
                **{k: v for k, v in result.items() if k != "plan"},
            ),
            indent=2,
        )
    )
