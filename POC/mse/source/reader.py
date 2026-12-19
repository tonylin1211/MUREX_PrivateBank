# 統一處理 SQL Server 連線、查詢範圍和批次版本證據。
import hashlib
import json
import logging
import os
from mse.source.demo import create
import time



# 設定或資料契約未滿足，須先查明原因才能採用結果。
class Blocked(Exception):
    pass


# 來源尚未就緒或讀取期間發生切批，排程可稍後再檢查。
class Waiting(Exception):
    pass


# 固定字典鍵的序列化順序，讓相同設定產生一致的抽樣與快取識別碼。
def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()


# 保留交易碼前導零，版本號也是識別資料列的一部分。
def key(row):
    parts = row["trade_key"], row["version_no"]
    if any(v is None or not str(v).strip() for v in parts):
        raise Blocked("INVALID_KEY")
    return parts


# 各次查詢獨立提交，呼叫端須先取得穩定讀取的確認並負責關閉連線。
def connect(c):
    timeout = c["timeout_seconds"]
    if not c.get("approved_stable_read"):
        raise Blocked("READ_CONTRACT_REQUIRED")
    if c["driver"] == "pymssql":
        try:
            import pymssql
        except ImportError as error:
            raise Blocked("INSTALL_PYMSSQL") from error
        if not os.getenv("MSE_USER") or not os.getenv("MSE_PASSWORD"):
            raise Blocked("MSSQL_CREDENTIALS_REQUIRED")
        db = pymssql.connect(server=c["host"], port=str(c["port"]), database=c["database"],
                             user=os.environ["MSE_USER"], password=os.environ["MSE_PASSWORD"],
                             login_timeout=timeout, timeout=timeout, autocommit=True)
        try:
            # 暫存表只在這條連線有效，初始化失敗時由此處釋放尚未交付的連線。
            if "demo_date" in c:
                create(db)
        except Exception:
            db.close()
            raise
        return db
    if c["driver"] != "odbc":
        raise Blocked("MSSQL_DRIVER_REQUIRED")
    import pyodbc
    # 唯讀意向用於路由，實際存取權仍須由資料庫端限制。
    db = pyodbc.connect("DSN="+c["dsn"]+";ApplicationIntent=ReadOnly",
                        timeout=timeout, autocommit=True)
    db.timeout = timeout
    return db


# 同一輪查詢共用工作階段、時窗及業務日，維持暫存表可見性。
class Reader:
    def __init__(self, db, c, sql, args):
        self.db, self.c, self.sql = db, c, sql
        self.params = (args.window, args.business_date)
        self.required = sorted(c["feeds"][args.window])

    # 回傳有序欄名與資料列。模板只展開上限及佔位符，交易鍵另以參數傳入。
    def query(self, name, keys=None):
        start = time.monotonic()
        limit = self.c["pool_limit"] if name == "pool" else self.c["row_limit"]
        # 多取一列偵測超限。母體可截斷並註記，明細截斷會造成假漏單。
        stmt = self.sql[name].replace("{limit}", str(limit+1))
        params = list(self.params)
        if keys:
            if stmt.count("{keys}") != 1:
                raise Blocked("KEY_FILTER_REQUIRED")
            stmt = stmt.replace("{keys}", " OR ".join(
                "(trade_key=? AND version_no=?)" for _ in keys))
            params.extend(v for k in keys for v in k)
        cursor = self.db.cursor()
        try:
            if self.c["driver"] == "pymssql":
                # pymssql 使用百分號佔位符，先跳脫模板原有的百分號。
                cursor.execute(stmt.replace("%", "%%").replace("?", "%s"), tuple(params))
            else:
                cursor.execute(stmt, params)
            names = [col[0] for col in cursor.description]
            if len(set(names)) != len(names):
                raise Blocked("DUPLICATE_COLUMN")
            rows = [dict(zip(names, row)) for row in cursor.fetchmany(limit+1)]
            if name != "pool" and len(rows) > limit:
                raise Blocked("ROW_LIMIT")
            if keys and any(key(row) not in keys for row in rows):
                raise Blocked("OUT_OF_SCOPE")
            return names, rows
        finally:
            cursor.close()
            logging.info("query=%s seconds=%.4f", name, time.monotonic()-start)

    # 每個必要來源須恰有一列成功紀錄，且共用截止時間，避免混合不同批次範圍。
    def versions(self):
        rows = [r for r in self.query("readiness")[1] if r["feed"] in self.required]
        if not rows or sorted(r["feed"] for r in rows) != self.required:
            raise Waiting("FEED_MISSING_OR_AMBIGUOUS")
        for r in rows:
            if (r["status"] != "SUCCESS" or str(r["business_date"]) != self.params[1]
                    or r["window_name"] != self.params[0]):
                raise Waiting("NOT_READY")
            if any(r.get(k) in (None, "") for k in ("batch","revision","cutoff","completed_at")):
                raise Waiting("UNKNOWN_VERSION")
            if self.c.get("requires_static") and not r.get("static_version"):
                raise Waiting("UNKNOWN_STATIC")
        if len({r["cutoff"] for r in rows}) != 1:
            raise Waiting("INCOMPATIBLE_CUTOFF")
        # 只保留版本比對及報告所需欄位，按來源排序避免資料列順序造成誤判。
        fields = ("window_name","business_date","feed","batch","revision","cutoff",
                  "completed_at","status","filter_version","static_version","scheduled_at")
        return [{f:r.get(f) for f in fields} for r in sorted(rows, key=lambda r:r["feed"])]
