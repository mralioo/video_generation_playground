#!/usr/bin/env python3
"""
compliance_check.py — scan a hijra_prompts CSV for respect-rule violations.

Runs pipeline.compliance.check_compliance() on every row's `prompt` against
its `respect_lock` flag and prints a violation report. Exits non-zero if any
hard violation is found (CI-friendly).

Usage:
  python compliance_check.py prompts/hijra_prompts.csv
"""

import csv
import sys

from pipeline.compliance import check_compliance


def main():
    if len(sys.argv) != 2:
        print("Usage: python compliance_check.py <csv-path>")
        sys.exit(1)

    csv_path = sys.argv[1]
    with open(csv_path, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    total_violations = 0
    for row in rows:
        respect_locked = row.get("respect_lock", "no").strip().lower() == "yes"
        prompt = row.get("prompt", "").strip()
        result = check_compliance(prompt, respect_locked)
        if not result.ok:
            total_violations += len(result.violations)
            print(f"[{row['id']}] respect_lock={respect_locked}")
            for v in result.violations:
                print(f"    ⚠ {v}")

    print(f"\nScanned {len(rows)} scenes. {total_violations} violation(s) found.")
    sys.exit(1 if total_violations else 0)


if __name__ == "__main__":
    main()
