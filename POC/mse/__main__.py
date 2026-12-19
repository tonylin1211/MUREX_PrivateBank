# 命令列入口以 JSON 回報作業狀態，讓排程可另外判斷業務結果。
import argparse
import json
import logging
import os
import re
from datetime import date
from mse.runtime.runner import run, Blocked, Waiting


# 結束碼 0 包含已完成及重用報告，2 表示參數錯誤、等待或受阻，1 表示執行失敗。
def main():
    # 限制新建日誌與報告的存取權，既有檔案的權限不受影響。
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
        # profile 會成為目錄名稱，限制字元以排除路徑分隔符號。
        if not re.fullmatch("[A-Za-z0-9_-]+",args.profile):
            raise Blocked("INVALID_PROFILE")
        response = run(args)
        code = 0
    except (Waiting,Blocked) as error:
        response = dict(status="WAITING" if isinstance(error,Waiting) else "BLOCKED",reason=str(error))
        code = 2
    # 驅動程式的錯誤訊息可能含連線資訊，對外只回報例外型別。
    except Exception as error:
        response = dict(status="ERROR",reason=type(error).__name__)
        code = 1
    logging.log(logging.ERROR if code else logging.INFO,"%s",response)
    print(json.dumps(response))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
