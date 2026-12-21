"""Tests read only historical data and saved results. No optimisation runs."""

import unittest
from fractions import Fraction

import numpy as np
from gurobipy import GRB
from measure import credit, distances, inferred_capacity
from source import BASE, OUT, case, design, factors, json, mapping, parse, sha
from summary import allplans, read
from validate import PANEL, status, verify


class AuditTests(unittest.TestCase):
    def test_parser(self):
        self.assertEqual(parse(b"\r\n\x1a")[0], [])
        self.assertEqual(parse(b"1, 0.80\r\n\x1a")[0], [[1, 0.8]])
        for malformed in (b"1, ,2", b"1,,2", b"NaN", b"0.001", b"\xff", b"1\x1a2"):
            with self.assertRaises(ValueError):
                parse(malformed)

    def test_mapping(self):
        mp = mapping()
        self.assertEqual(len(mp), 751)
        self.assertEqual(mp["test0401"], "X11117a")
        self.assertEqual(mp["test0940"], "X32429e")
        self.assertEqual(len(design(dict(reversed(list(mp.items()))))), 540)
        bad = mp.copy()
        bad["test0401"] = mp["test0402"]
        with self.assertRaises(ValueError):
            design(bad)
        self.assertEqual(len({(v[1], v[5]) for v in PANEL}), 9)

    def test_archive(self):
        rows = read("prn_checks")
        self.assertEqual(len(rows), 8261)
        self.assertEqual(sum(r["phase_iii"] == "True" for r in rows), 5940)
        self.assertTrue(all(v["archive_match"] == "True" for v in rows))
        for line in (OUT / "sources.sha256").read_text().splitlines():
            h, k = line.split("  ", 1)
            scope, key = k.split("/", 1)
            from source import DATA

            self.assertEqual(
                sha(((DATA if scope == "data" else BASE) / key).read_bytes()), h
            )

    def test_formula(self):
        for folder, x in design(mapping()).items():
            f = factors(x)
            a, _, _ = case(folder)
            floor, ideal = inferred_capacity(
                f["products"], f["tbo"], 11 if x[4] == "1" else 43, f["target_pct"]
            )
            self.assertTrue(0 <= ideal - floor < 1)
            self.assertEqual(a["capacity"], [floor] * 20)

    def test_permutation_and_chronology(self):
        a = np.array(case("test0401")[0]["demand"])
        self.assertEqual(distances(a, a[::-1])[0], 0)
        self.assertGreater(distances(a, a[:, ::-1])[0], 0)
        self.assertIsNone(distances(a[:1, :3], a[:1, :3])[0])
        self.assertEqual(distances(a[:1, :3], a[1:2, :3])[0], 1)
        self.assertEqual(credit([Fraction(1, 2)] * 5)[0], (Fraction(1, 5), 0))
        self.assertEqual(
            credit([Fraction(x) for x in [0, 0, 1, 1]])[0][0], Fraction(1, 2)
        )

    def test_distances(self):
        from scipy.optimize import linprog
        from scipy.spatial.distance import cdist

        pairs = read("similarity_analysis")
        self.assertEqual(len(pairs), 1080)
        mp = {v: k for k, v in design(mapping()).items()}
        for p in pairs:
            a, b = [np.array(case(mp[p[k]])[0]["demand"]) for k in ["left", "right"]]
            match = np.array(json.loads(p["paired_rows_1based"])) - 1
            self.assertEqual(sorted(match), list(range(len(a))))
            self.assertEqual(abs(a - b[match]).sum(), int(p["numerator"]))
            self.assertEqual(a.sum() + b.sum(), int(p["denominator"]))
        # Dual check against the assignment LP for selected historical pairs at every size.
        for p in pairs[::120]:
            a, b = [np.array(case(mp[p[k]])[0]["demand"]) for k in ["left", "right"]]
            n = len(a)
            lp = linprog(
                cdist(a, b, "cityblock").ravel(),
                A_eq=np.vstack(
                    [np.kron(np.eye(n), np.ones(n)), np.tile(np.eye(n), (1, n))]
                ),
                b_eq=np.ones(2 * n),
            )
            self.assertTrue(lp.success)
            self.assertAlmostEqual(lp.fun, int(p["numerator"]))
        self.assertEqual(len(read("cross_configuration")), 48330)
        loo = read("leave_one_out")
        self.assertEqual(len(loo), 2160)
        self.assertAlmostEqual(sum(float(r["credit"]) for r in loo), 540)
        self.assertAlmostEqual(sum(float(r["excess"]) for r in loo), 0)

    def test_states(self):
        self.assertEqual(status(GRB.TIME_LIMIT, 0), "unresolved")
        self.assertEqual(status(GRB.TIME_LIMIT, 1), "feasible_unproven")
        self.assertEqual(status(GRB.INF_OR_UNBD, 0), "unresolved")
        self.assertEqual(status(GRB.INFEASIBLE, 0), "infeasible")
        self.assertEqual(status(GRB.OPTIMAL, 1), "optimal")

    def test_plans(self):
        rows = list(allplans(design(mapping())))
        self.assertEqual(len(rows), 540)
        rec = json.loads((OUT / "plans/X11117a.json").read_bytes())
        with self.assertRaises(ValueError):
            verify(case("test0401")[0], rec["plan"], rec["incumbent"] + 1)
        self.assertEqual(
            sum(v["plan_verified"] for v in rows),
            sum(int(r["feasible"]) for r in read("eligibility_report")),
        )
        self.assertEqual(len(read("configuration_catalogue")), 108)


if __name__ == "__main__":
    unittest.main()
