# Copyright 2025 Brigham Young University. All rights reserved.
"""Check the server setup before or after a deployment: python3 preflight.py [--slack]

Changes nothing. --slack also contacts Slack to check the bot token and its scopes.
Exits with 1 if any check fails.
"""

import sys

# Must run before importing bot, which uses syntax that older versions can't load.
if sys.version_info < (3, 10):
    sys.exit("[FAIL] Python: 3.10 or newer is required, but this is " + sys.version.split()[0])

sys.dont_write_bytecode = True

import argparse
import getpass


def main() -> int:
    parser = argparse.ArgumentParser(description="Check the server setup without changing anything.")
    parser.add_argument("--slack", action="store_true",
                        help="also contact Slack to check the bot token and its scopes")
    args = parser.parse_args()

    try:
        from bot import checks
    except ImportError as e:
        print(f"[FAIL] Python: a required module is missing: {e}")
        return 1

    try:
        user = getpass.getuser()
    except (KeyError, ImportError, OSError):
        user = "unknown"
    print(f"Checking from the command line as {user}.")
    results = checks.run_checks()
    if args.slack:
        results += checks.check_slack()
    for result in results:
        print(result)

    failed = sum(result.status == checks.FAIL for result in results)
    print(f"\n{failed} failed." if failed else "\nNothing failed.")
    print("The web server may use a different account, PHP, and Python. After deploying, run /bottest "
          "in Slack as a TA to repeat these checks there.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
