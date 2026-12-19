"""獨立安裝工具庫、字典庫。僅對受控的 SQL 檔案執行 DDL。"""
import argparse
import logging
import os
from pathlib import Path
import re
import time
import tomllib

import pymssql

ROOT = Path(__file__).resolve().parent


# 依最後修改時間清理部署日誌，保留當日使用中的檔案。相對路徑以安裝包為準。
def setup_logs(cfg):
    days = cfg["log_retention_days"]
    if type(days) is not int or days < 1:
        raise ValueError("log_retention_days 必須為正整數")
    folder = ROOT / cfg["log_directory"]
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / time.strftime("bootstrap-%Y-%m-%d.log")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        handlers=[logging.FileHandler(path, encoding="utf8"), logging.StreamHandler()])
    for old in folder.glob("bootstrap-????-??-??.log"):
        if old != path and old.stat().st_mtime < time.time() - days * 86400:
            old.unlink()
            logging.info("清除過期日誌 %s", old.name)


# 資料庫識別字無法以查詢參數綁定，組合 DDL 前先限制字元並排除系統庫與重名。
def databases(cfg):
    names = {role: cfg[role + "_database"] for role in ("tools", "dictionary")}
    seen = {"master", "model", "msdb", "tempdb", "resource"}
    for name in names.values():
        if not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]{0,127}", name) or name.lower() in seen:
            raise ValueError("資料庫名稱無效、重複或為系統庫")
        seen.add(name.lower())
    return names


# 供保證回傳一列的中繼資料查詢使用，物件不存在時欄位值可為 NULL。
def scalar(cur, query, params=()):
    cur.execute(query, params)
    return cur.fetchone()[0]


# 只補缺表並檢查必要欄位。型別衝突交由 DBA 處理，不對現有資料進行轉型。
def ensure_table(cur, ddl, check):
    # 每個 GO 區段只允許一個 CREATE TABLE，每個欄位各佔一行。
    table = re.match(r"CREATE TABLE (mse\.\w+) \(", ddl)[1]
    if not scalar(cur, "SELECT OBJECT_ID(%s, 'U')", (table,)):
        if check:
            raise ValueError(f"缺少資料表 {table}")
        logging.info("建立 %s", table)
        cur.execute(ddl)
    cur.execute("""SELECT name, TYPE_NAME(system_type_id), max_length, is_nullable
                   FROM sys.columns WHERE object_id=OBJECT_ID(%s)""", (table,))
    actual = {name: (kind, size, nullable) for name, kind, size, nullable in cur.fetchall()}
    # 依安裝包的固定格式解析欄位，未比較鍵約束及數值精度。
    for line in ddl.splitlines()[1:-1]:
        if line.strip().startswith(("PRIMARY KEY ", "UNIQUE ")):
            continue
        column = re.match(r"    ([a-z_]\w*) (\w+)(?:\((\d+)(?:,\d+)?\))? (.*)", line)
        if not column:
            raise ValueError(f"無法檢查 {table} 的欄位定義")
        name, kind, length, options = column.groups()
        found = actual.get(name)
        if (not found or found[0] != kind or found[2] != options.startswith("NULL")
                or (kind.endswith("char") and found[1] != int(length) * (2 if kind == "nvarchar" else 1))):
            raise ValueError(f"欄位不相容 {table}.{name}")
    logging.info("已檢查 %s", table)


# 每次處理一個資料庫。檢查模式不建庫、建表或補入詞彙。
def install(cur, role, name, check):
    logging.info("檢查資料庫 %s", name)
    # 建庫須在明確交易外執行。後續建表失敗時，已建立的資料庫仍會保留。
    cur.execute("USE master")
    if scalar(cur, "SELECT DB_ID(%s)", (name,)) is None:
        if check:
            raise ValueError(f"缺少資料庫 {name}")
        logging.info("建立資料庫 %s", name)
        cur.execute(f"CREATE DATABASE [{name}]")
    cur.execute(f"USE [{name}]")
    cur.execute("SET XACT_ABORT ON")
    # 同一庫的建表與字典初始化共用交易，失敗時不影響已完成的另一庫。
    cur.execute("BEGIN TRANSACTION")
    try:
        if not check:
            cur.execute("IF SCHEMA_ID('mse') IS NULL EXEC('CREATE SCHEMA mse AUTHORIZATION dbo')")
        for ddl in (ROOT / f"{role}.sql").read_text(encoding="utf8").strip().split("\nGO\n"):
            ensure_table(cur, ddl, check)
        if role == "dictionary":
            if not check:
                cur.execute((ROOT / "terms.sql").read_text(encoding="utf8"))
            count = scalar(cur, """SELECT COUNT(*) FROM mse.BusinessTerm
                                   WHERE term_code IN ('BUY_SELL','AMOUNT','RATE','DATE')""")
            if count != 4:
                raise ValueError("預設字典項目不完整")
        cur.execute("COMMIT")
    except Exception:
        cur.execute("IF @@TRANCOUNT > 0 ROLLBACK")
        raise
    logging.info("%s 完成", name)


# 從安裝包載入設定，帳密只從環境取得，回傳碼供部署腳本判斷是否成功。
def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="僅檢查，不建立或寫入")
    args = parser.parse_args()
    try:
        cfg = tomllib.loads((ROOT / "config.toml").read_text(encoding="utf8"))
        setup_logs(cfg)
        names = databases(cfg)
        if not all(os.getenv(key) for key in ("MSE_USER", "MSE_PASSWORD")):
            raise ValueError("請設定 MSE_USER 和 MSE_PASSWORD")
        logging.info("開始 %s", "檢查" if args.check else "安裝")
        with pymssql.connect(server=cfg["host"], port=cfg["port"], database="master",
                             user=os.environ["MSE_USER"], password=os.environ["MSE_PASSWORD"],
                             login_timeout=cfg["timeout_seconds"], timeout=cfg["timeout_seconds"],
                             autocommit=True) as db, db.cursor() as cur:
            for role, name in names.items():
                install(cur, role, name, args.check)
        return 0
    except Exception as error:
        reason = str(error) if isinstance(error, (ValueError, OSError, KeyError)) else type(error).__name__
        code = error.args[0] if error.args and isinstance(error.args[0], int) else "-"
        logging.error("部署或檢查失敗 %s SQL code=%s", reason, code)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
