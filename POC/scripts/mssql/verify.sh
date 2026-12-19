#!/usr/bin/env bash
# 從專案根目錄使用 Python 3.12 驗證示範環境，必要時建立虛擬環境並安裝相依套件。
set -euo pipefail
umask 077
cd "$(dirname "$0")/../.."
trap 'unset MSE_PASSWORD' EXIT
# 先驗證網路端點，讓 TCP 失敗與後續驅動程式或登入問題分開呈現。
python3.12 - <<'PY'
from pathlib import Path
import socket
import tomllib
from mse.runtime.runner import setup
import logging

cfg = tomllib.loads(Path("profiles/fx_spot_demo/config.toml").read_text())
setup(cfg)
try:
    with socket.create_connection((cfg["host"],cfg["port"]),cfg["timeout_seconds"]):
        logging.info("MSSQL TCP connected")
except OSError as error:
    logging.error("MSSQL TCP %s",type(error).__name__)
    raise SystemExit(f"TCP 連線失敗 {error}")
PY
if [[ ! -x .venv/bin/python ]]; then
    uv venv --python python3.12 .venv
fi
if ! .venv/bin/python -c 'import pymssql' 2>/dev/null; then
    uv pip install --python .venv/bin/python -e .
fi
# 非互動排程無法讀取終端輸入，缺少任一登入變數時立即停止。
if [[ ! -t 0 && ( -z ${MSE_USER:-} || -z ${MSE_PASSWORD:-} ) ]]; then
    echo "非互動執行需要 MSE_USER 和 MSE_PASSWORD，或請在終端機執行驗證。" >&2
    exit 2
fi
if [[ -z ${MSE_USER:-} ]]; then read -rp 'SQL Server 測試帳號：' MSE_USER; fi
if [[ -z ${MSE_PASSWORD:-} ]]; then
    read -rsp 'SQL Server 密碼：' MSE_PASSWORD
    printf '\n'
fi
export MSE_USER MSE_PASSWORD
.venv/bin/python - <<'PY'
from pathlib import Path
import tomllib
from contextlib import closing
from mse.source.reader import connect
from mse.runtime.runner import setup
import logging
cfg = tomllib.loads(Path("profiles/fx_spot_demo/config.toml").read_text())
setup(cfg)
try:
    # 示範表只存在於初始化時使用的連線，須在關閉前核對總筆數。
    with closing(connect(cfg)) as db, db.cursor() as cur:
        cur.execute("SELECT CONVERT(varchar(64), SERVERPROPERTY('ProductVersion')), (SELECT COUNT(*) FROM #trades)")
        version, total = cur.fetchone()
        if not version or total != cfg["demo_expected_rows"]:
            raise ValueError("demo")
        print("SQL Server", version, "合成交易", total)
        logging.info("MSSQL demo verified")
except Exception as error:
    logging.error("MSSQL verification %s",type(error).__name__)
    raise SystemExit(f"SQL Server 登入或建表失敗 {type(error).__name__} {error.args[0] if error.args and isinstance(error.args[0], int) else ''}")
PY
# 只對此測試程序啟用實機測試，後續命令另以正式入口驗證報告。
MSE_INTEGRATION=1 .venv/bin/python -m unittest discover -s tests -v
run_demo() {
    .venv/bin/python -m mse run --profile fx_spot_demo "$@"
}
run_demo --mode regression --window intraday
run_demo --mode discover --target BUY_SELL --window intraday
demo_date=$(.venv/bin/python -c 'import tomllib; print(tomllib.load(open("profiles/fx_spot_demo/config.toml","rb"))["demo_date"])')
run_demo --mode regression --window eod --business-date "$demo_date"
