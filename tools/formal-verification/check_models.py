"""Run named SMT-LIB queries and check the expected classification of each."""
import argparse
from collections import Counter
import json
from pathlib import Path

import z3

HERE = Path(__file__).resolve().parent
SCOPES = {
    "rules": [
        ("I01", "authorized"), ("I02", "(= requested 1)"), ("I03", "(= requested 2)"),
        ("I04", "(and (= section 1) (= requested 1))"),
        ("I05", "(and (= operation 2) authorized)"),
        ("I06", "(and cancelled (not (= before requested)))"),
        ("I07", "(and (not revision-current) (not (= before requested)))"),
        ("I08", "(and confirmation-needed (not token-current) approve (not (= before requested)))"),
        ("I09", "(and confirmation-needed revision-current (not cancelled))"),
        ("I10", "(and status-loss reset-child revision-current (not cancelled))"),
        ("I11", "(and linked-before reset-child revision-current (not cancelled))"),
        ("I12", "(and lost-valued-auto revision-current (not cancelled))"),
        ("I13", "(and child-listed structured (= section 2) (= key 1))"),
        ("I14", "(and child-listed structured (= section 2) (= key 1))"),
        ("I15", "(and authorized (not (= before requested)))"),
        ("I16", "(and plan changed-comment (not (= before requested)))"),
    ],
    "economy": [
        ("E01", "(and has-S (< S P))"), ("E02", "(and has-S (= S P))"),
        ("E03", "(> B 0)"), ("E04", "(= 0 E B)"),
        ("E05", "(<= (+ E delta) L)"), ("E06", "(<= (+ B delta) L)"),
        ("E07", "(and (not included) known (> amount 0))"),
        ("E08", "(and (not included) (> amount 0))"),
        ("E09", "(and included (not known) other-included other-known (= other-amount 0))"),
        ("E10", "(not (= market next-market))"), ("E11", "(and has-S (< S P))"),
        ("E12", "(< T 0)"), ("E13", "(< C 0)"), ("E14", "(> E 0)"),
        ("E15", "(and (> B 0) (> E 0))"), ("E16", "(> T 0)"),
    ],
    "linked": [
        ("L01", "active-after"), ("L02", "(and active-before (not active-after))"),
        ("L03", "(and source-title-changed known-before (not included-before))"),
        ("L04", "(and (not active-before) active-after)"), ("L05", "active-before"),
    ],
    "showcase": [
        ("S01", "(and (= mode 2) (= link 0))"), ("S02", "(and (= mode 2) (= link 1) approved)"),
        ("S03", "(and (= mode 0) (= link 2) approved)"), ("S04", "(and (= mode 1) (= link 0))"),
        ("S05", "(and (= mode 2) (= link 2) new-car)"), ("S06", "(and (= provider 2) (not redis-ready))"),
        ("S07", "(and (= link 0) (not (= mode 1)) (not redis-ready))"),
        ("S08", "(and (= provider 1) on-cooldown)"), ("S09", "(and (= link 2) (not new-car))"),
        ("S10", "(and (= mode 2) (= link 3) approved)"), ("S11", "(and (= mode 2) (= link 0) alias)"),
        ("S12", "(and (= provider 2) on-cooldown)"), ("S13", "(and (= provider 2) (not address-allowed))"),
    ],
    "contracts": [
        ("R01", "(and same-key same-owner same-command (not current-revision) (not valid-token))"),
        ("R02", "(and same-key same-owner (not same-command))"),
        ("R03", "(and same-key (not same-owner) (not owner-of-car))"),
        ("R04", "(and (not replay-visible) owner-of-car (not current-revision))"),
        ("R05", "(and (not replay-visible) owner-of-car current-revision plan-needed (not valid-token))"),
    ],
}
CONTROLS = {
    "rules": [("I13", 1), ("I11", 2), ("I06", 3), ("I08", 4)],
    "economy": [("E03", 1), ("E03", 2), ("E07", 3)],
    "linked": [("L01", 1), ("L02", 2), ("L03", 3), ("L02", 4)],
    "showcase": [("S02", 1), ("S06", 2), ("S12", 3), ("S13", 4)],
}
EXPECTED_WITNESSES = {"I14", "I16"}
DEPENDENT_INSPECTION_RULES = {"I05", "I06", "I07", "I08"}


def query(model, name, expected, *expressions, witness=False):
    assertions = "\n".join(f"(assert (! {expr} :named premise_{i}))"
                           for i, expr in enumerate(expressions, 1))
    solver = z3.Solver()
    solver.set(timeout=5000)
    solver.from_string(model + "\n" + assertions)
    result = str(solver.check())
    row = dict(query=name, result=result, expected=expected)
    if result == "unknown":
        row["reason"] = solver.reason_unknown()
    if witness and result == "sat":
        model_values = solver.model()
        row["witness"] = {
            str(symbol): str(model_values[symbol])
            for symbol in sorted(model_values.decls(), key=str)
            if not str(symbol).startswith(("premise_", "legal_", "accepted_input"))
        }
    return row


def verify(*, fix=False):
    rows = []
    expected_witnesses = EXPECTED_WITNESSES - {"I16"} if fix else EXPECTED_WITNESSES
    for name, rules in SCOPES.items():
        filename = "rules-r3-fix" if fix and name == "rules" else name
        model = (HERE / f"{filename}.smt2").read_text(encoding="utf-8")
        if filename == "rules-r3-fix":
            rules = [(rule, "automatic-loss" if rule == "I16" else guard) for rule, guard in rules]
        ids = [rule for rule, _ in rules]
        normal = ["implementation"]
        if name != "contracts":
            normal.append("(= fault 0)")
        rows.append(query(model, f"{name}/requirements-compatible", "sat", *ids))
        rows.append(query(model, f"{name}/initial-state", "sat"))
        for rule, guard in rules:
            rows.append(query(model, f"{rule}/premises", "sat", *normal, guard))
            # The violation is checked across the entire model, without the sample guard.
            expected = "sat" if rule in expected_witnesses else "unsat"
            rows.append(query(model, f"{rule}/violation", expected, *normal, f"(not {rule})",
                              witness=expected == "sat"))
            if name == "rules":
                independent = "unsat" if rule in DEPENDENT_INSPECTION_RULES else "sat"
                rows.append(query(model, f"{rule}/without-rule", independent,
                                  *(other for other in ids if other != rule), f"(not {rule})"))
        controls = list(CONTROLS.get(name, []))
        if filename == "rules-r3-fix":
            controls.append(("I16", 5))
            comment_cases = {
                "same-status-explicit-clear": "(and (= before requested) prior-comment (not next-comment) (not plan) (not comment-visible))",
                "status-change-retains-comment": "(and (= before 2) (= requested 1) prior-comment same-comment (not plan) (not comment-visible))",
                "status-change-explicit-replacement": "(and (= before 2) (= requested 1) prior-comment next-comment (not same-comment) (not plan) (not comment-visible))",
                "status-change-no-prior-comment": "(and (= before 2) (= requested 0) structured (not prior-comment) plan (not comment-visible))",
                "cancelled-automatic-loss": "(and automatic-loss cancelled persisted-comment (not plan))",
                "confirmed-automatic-loss": "(and automatic-loss plan approve token-current comment-visible (not persisted-comment))",
            }
            for label, selector in comment_cases.items():
                rows.append(query(model, f"comment/{label}", "sat", *normal, selector))
        for rule, fault in controls:
            rows.append(query(model, f"{rule}/negative-{fault}", "sat", "implementation",
                              f"(= fault {fault})", f"(not {rule})", witness=True))
        if name == "rules":
            for section in range(4):
                for before in range(3):
                    for after in range(3):
                        selector = f"(and (= section {section}) (= before {before}) (= requested {after}) authorized)"
                        rows.append(query(model, f"transition/{section}/{before}/{after}", "sat",
                                          *normal, selector))
        if name == "economy":
            cases = {
                "minimum": ("sat", "(and (= P 1) (not has-S) (= E 0) (= B 0) (= C 1))"),
                "max": ("sat", "(and (= P L) (= E L) (= B 0) (= C (* 2 L)))"),
                "negative-cost": ("sat", "(and (= P 1) (= E 0) (= B L) (< C 0))"),
                "target-zero": ("sat", "(and (= P 1) (= E 1) (= B 0) (= T 0))"),
                "null-with-zero": ("sat", "(and included (not known) other-included other-known (= other-amount 0) (= U 1))"),
                "two-excluded": ("sat", "(and (not included) (not other-included) known other-known (> amount 0) (> other-amount 0) (= subtotal 0))"),
                "invalid-negative": ("unsat", "(< amount 0)"),
                "above-listing": ("unsat", "(and has-S (> S P))"),
                "type-overflow": ("unsat", "(or (< C (- 9007199254740991)) (> A 9007199254740991) (> T 9007199254740991) (< G (- 9007199254740991)))"),
            }
            for label, (expected, selector) in cases.items():
                rows.append(query(model, f"edge/{label}", expected, *normal, selector))
    return dict(z3=z3.get_version_string(), rules=sum(map(len, SCOPES.values())),
                counts=dict(Counter(row["result"] for row in rows)), checks=rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--fix", action="store_true", help="Check the R3-Fix comment semantics")
    args = parser.parse_args()
    report = verify(fix=args.fix)
    payload = json.dumps(report, indent=2, ensure_ascii=False) + "\n"
    if args.output:
        args.output.write_text(payload, encoding="utf-8")
    print(f"Z3 {report['z3']}, {report['rules']} rules, {len(report['checks'])} checks: {report['counts']}")
    failures = [row for row in report["checks"] if row["result"] != row["expected"]]
    for failure in failures:
        print(json.dumps(failure, ensure_ascii=False))
    return bool(failures)


if __name__ == "__main__":
    raise SystemExit(main())
