import argparse
import json
import logging
import os
import re
from datetime import date
from mse.runtime.runner import run, Blocked, Waiting


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(prog="mse run")
    parser.add_argument("command",choices=["run"])
    parser.add_argument("--profile",required=True)
    parser.add_argument("--mode",choices=["regression","discover"],required=True)
    parser.add_argument("--target")
    parser.add_argument("--window",choices=["intraday","eod"],required=True)
    parser.add_argument("--business-date",type=lambda s:date.fromisoformat(s).isoformat())
    args = parser.parse_args()
    try:
        if not re.fullmatch("[A-Za-z0-9_-]+",args.profile):
            raise Blocked("INVALID_PROFILE")
        response = run(args)
        code = 0
    except (Waiting,Blocked) as error:
        response = dict(status="WAITING" if isinstance(error,Waiting) else "BLOCKED",reason=str(error))
        code = 2
    except Exception as error:
        response = dict(status="ERROR",reason=type(error).__name__)
        code = 1
    logging.log(logging.ERROR if code else logging.INFO,"%s",response)
    print(json.dumps(response))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
