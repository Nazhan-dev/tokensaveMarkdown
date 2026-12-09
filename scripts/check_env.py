"""Print a local environment report. Run: python scripts/check_env.py --keychain-test"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.core.doctor import format_report, run_checks  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Check TokenSave Markdown dependencies.")
    parser.add_argument(
        "--keychain-test",
        action="store_true",
        help="Write, read, and delete a test secret in the OS keychain.",
    )
    args = parser.parse_args()

    checks = run_checks(keychain_test=args.keychain_test)
    print("TokenSave Markdown environment\n")
    print(format_report(checks))
    failed = [check for check in checks if check.required and not check.ok]
    print()
    if failed:
        print("Required checks failed.")
        return 1
    print("Required checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
