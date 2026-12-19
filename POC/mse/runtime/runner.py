# 協調一次分析的設定檢查、版本判斷、抽樣、比對與報告發布。
import hashlib
from mse.runtime.report import page_for
import json
import logging
from mse.runtime.state import locked, remember
import tempfile
import time
import tomllib
from contextlib import closing
from datetime import datetime
from pathlib import Path

from mse.analysis.discovery import discover
from mse.analysis.regression import compare
from mse.analysis.sample import sample
from mse.source.reader import Blocked, Waiting, Reader, connect, digest


# 引擎識別碼涵蓋套件下的 Python 與 SQL 原始檔，註解異動也會觸發重算。
def engine_version():
    package = Path(__file__).resolve().parents[1]
    return digest({str(p.relative_to(package)): hashlib.sha256(p.read_bytes()).hexdigest()
                   for p in package.rglob("*") if p.suffix in {".py", ".sql"}})


# 以日誌檔名上的本機日期計算保留天數，清理失敗記錄警告並繼續分析。
def setup(c):
    root = Path(c["output"])
    logs = root/"logs"
    logs.mkdir(parents=True, exist_ok=True)
    today = datetime.now().date()
    logging.basicConfig(filename=logs/f"mse-{today}.log",level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s",force=True)
    for path in logs.glob("mse-????-??-??.log"):
        try:
            age = (today-datetime.strptime(path.stem,"mse-%Y-%m-%d").date()).days
            if age >= c["log_retention_days"]:
                path.unlink()
        except (ValueError,OSError):
            logging.warning("log cleanup failed")
    return root


# 在輸出目錄下暫存兩份報告，回讀驗證後整個目錄一起改名，避免讀到半成品。
def publish(root, token, report):
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        folder = Path(tmp)
        payload = json.dumps(report,default=str,ensure_ascii=False,indent=2,allow_nan=False)
        (folder/"report.json").write_text(payload,encoding="utf8")
        page = page_for(json.loads(payload))
        (folder/"report.html").write_text(page,encoding="utf8")
        if (json.loads((folder/"report.json").read_bytes())["id"] != token
                or (folder/"report.html").read_text(encoding="utf8") != page):
            raise OSError("report validation")
        (folder/"checksum").write_text(digest([payload,page]),encoding="ascii")
        folder.rename(root/token)


# 探索只提供候選。回歸僅有預期差異或容許誤差時，仍可判為樣本相符。
def analyze(reader, c, args, aliases, selected):
    if args.mode == "discover":
        raw = reader.query("raw",selected)[1]
        return "CANDIDATES_ONLY", discover(selected,raw,c,args.target,aliases)
    issues = compare(selected,reader.query("baseline",selected),
                     reader.query("candidate",selected),c,aliases)
    unexpected = issues.keys()-{"EXPECTED","TOLERATED"}
    return ("DIFFERENCES" if unexpected else "MATCH_ON_SAMPLE"), issues


# 一次嘗試使用一條連線，回傳作業狀態、業務結果及報告位置。
def execute(args,c,sql,root):
    start = time.monotonic()
    with closing(connect(c)) as db:
        reader = Reader(db,c,sql,args)
        versions = reader.versions()
        hashes = {name:hashlib.sha256(stmt.encode()).hexdigest() for name,stmt in sql.items()}
        # 將主檔版本獨立保存，才能在交易版本不變時辨識主檔更新。
        trade_versions = [{k:v for k,v in row.items() if k!="static_version"} for row in versions]
        series = digest([vars(args),c,hashes,trade_versions,engine_version()])
        static = digest([r.get("static_version") for r in versions])
        ref = root / (series + ".version")
        previous = ref.read_text() if ref.exists() else None
        token = digest([series,static])
        folder = root/token
        # 重用前檢查兩份報告與識別碼。損壞時保留現場，避免覆寫排查證據。
        if folder.exists():
            payload = (folder/"report.json").read_text(encoding="utf8")
            page = (folder/"report.html").read_text(encoding="utf8")
            if digest([payload,page]) != (folder/"checksum").read_text(encoding="ascii"):
                raise Blocked("INVALID_REPORT")
            old = json.loads(payload)
            if old["id"] != token or not (folder/"report.html").stat().st_size:
                raise Blocked("INVALID_REPORT")
            if reader.versions()!=versions:
                raise Waiting("VERSION_CHANGED")
            status, result = "SKIPPED",old["result"]
        else:
            pool = reader.query("pool")[1]
            bounded = pool[:c["pool_limit"]]
            selected,gaps = sample(bounded,c)
            # 依樣本順序建立本次報告的交易別名，跨樣本不可直接用別名對帳。
            aliases = {k:f"T{i:03}" for i,k in enumerate(selected,1)}
            # 分析後再查一次來源版本。若期間切批，放棄本次結果，避免發布混批報告。
            result,details = analyze(reader,c,args,aliases,selected)
            if reader.versions()!=versions:
                raise Waiting("VERSION_CHANGED")
            if c.get("requires_static"):
                gaps["static_issues"] = [
                    aliases[k] for k,r in selected.items() if r.get("static_matches") != 1
                ][:c["max_examples"]]
                if gaps["static_issues"] and result=="MATCH_ON_SAMPLE":
                    raise Blocked("STATIC_MISSING_OR_AMBIGUOUS")
            gaps["unknown_filter"] = [r["feed"] for r in versions if not r.get("filter_version")]
            gaps["no_independent_pool"] = not c["independent_pool"]
            timing = {}
            for r in versions:
                if r.get("scheduled_at"):
                    timing[r["feed"]] = (datetime.fromisoformat(str(r["completed_at"]))-
                                         datetime.fromisoformat(str(r["scheduled_at"]))).total_seconds()
            status = "COMPLETED"
            summary = dict(**vars(args),static_changed=bool(previous and previous!=static),versions=versions,delay_seconds=timing,sql=hashes,
                           baseline_revision=c.get("baseline_revision"),rules=c["rules_version"],
                           pool=len(bounded),sample=len(selected),truncated=len(pool)>len(selected),
                           pool_capped=len(pool)>len(bounded),sample_ref=digest(list(selected)),
                           seconds=round(time.monotonic()-start,4))
            action = {"MATCH_ON_SAMPLE":"僅樣本相符，請留意未覆蓋分組。",
                      "DIFFERENCES":"依例外別名及欄位核對來源、Filter 與兩版 SQL。",
                      "CANDIDATES_ONLY":"以獨立答案核對候選欄位與保留組，勿自動採用。"}
            report = dict(id=token,status=status,result=result,scope="SAMPLE_ONLY",
                          summary=summary,coverage=gaps,details=details,next_action=action[result])
            publish(root,token,report)
        # 報告發布或驗證成功後才更新索引，中途失敗可由下次執行補登。
        remember(ref, static)
        return dict(status=status,result=result,report=str(folder/"report.json"))


# 先驗證設定與 SQL，再取得輸出目錄鎖。所有重試都在同一把鎖內。
def run(args):
    directory = Path("profiles")/args.profile
    c = tomllib.loads((directory/"config.toml").read_text(encoding="utf8"))
    for name in ("log_retention_days","timeout_seconds","pool_limit","sample_limit","row_limit",
                 "max_examples","min_per_class"):
        if type(c[name]) is not int or c[name]<1:
            raise Blocked("INVALID_LIMIT")
    if not 0 <= c["discovery"]["holdout_percent"] < 100:
        raise Blocked("INVALID_HOLDOUT")
    if c.get("requires_static") and not c["independent_pool"]:
        raise Blocked("INDEPENDENT_POOL_REQUIRED")
    root = setup(c)
    logging.info("start %s %s %s",args.profile,args.mode,args.window)
    if not args.business_date:
        if args.window=="eod":
            raise Blocked("EOD_DATE_REQUIRED")
        args.business_date = c.get("demo_date",datetime.now().date().isoformat())
    if args.mode=="discover" and args.target not in c["discovery"]["targets"]:
        raise Blocked("TARGET_REQUIRED")
    names = ["pool","readiness"] + (["raw"] if args.mode=="discover" else ["baseline","candidate"])
    sql = {n:(directory/f"{n}.sql").read_text(encoding="utf8").strip() for n in names}
    if c["driver"]=="odbc":
        if "demo_date" in c or not c.get("dsn") or ";" in c["dsn"]:
            raise Blocked("INVALID_ODBC_CONFIG")
    # 核准摘要比對的是去除首尾空白後的 SQL，修改內文註解也會影響核准狀態。
    if "baseline" in sql and hashlib.sha256(sql["baseline"].encode()).hexdigest() != c.get("approved_hash"):
        raise Blocked("UNAPPROVED_BASELINE")
    for stmt in sql.values():
        if stmt.split(None,1)[0].upper() not in {"SELECT","WITH"} or ";" in stmt.rstrip(";"):
            raise Blocked("SELECT_TEMPLATE_REQUIRED")
    with locked(root):
        for attempt in range(c["retries"]+1):
            try:
                return execute(args,c,sql,root)
            except Exception as e:
                # 只對列出的驅動連線或逾時錯誤重做整輪讀取，避免沿用中斷的工作階段。
                transient = {"pyodbc": ("08S01","HYT00","HYT01","08001"),
                             "pymssql": (20003,20006,20017)}
                codes = transient.get(type(e).__module__.split(".")[0], ())
                if attempt >= c["retries"] or not e.args or e.args[0] not in codes:
                    raise
                logging.warning("transient read retry %d",attempt+1)
                time.sleep(c["retry_seconds"])
        raise Blocked("INVALID_RETRIES")
