# 整合測試使用 SQL Server 工作階段暫存表，離線測試以模擬連線驗證介面。
import json
import logging
import os
import shutil
import hashlib
import tomllib
import tempfile
import unittest
from argparse import Namespace
from mse.runtime.state import locked
from pathlib import Path
from unittest.mock import patch

from mse.analysis.regression import classify, compare
from mse.runtime.runner import run, Waiting, Blocked, Reader
from mse.source.reader import connect


# 每個案例在獨立工作目錄修改設定、SQL 和快取，結束後還原原工作目錄。
@unittest.skipUnless(os.environ.get("MSE_INTEGRATION") == "1", "需要 SQL Server 實機")
class Workflow(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        shutil.copytree("profiles/fx_spot_demo",Path(tmp.name)/"profiles/fx_spot_demo")
        self.addCleanup(os.chdir,Path.cwd())
        os.chdir(tmp.name)
        self.addCleanup(logging.basicConfig,force=True,handlers=[])
        self.changes = []
        self.startPatch = patch("mse.runtime.runner.connect", self.open_session)
        self.startPatch.start()
        self.addCleanup(self.startPatch.stop)
        self.args = Namespace(profile="fx_spot_demo",mode="regression",target=None,
                              window="intraday",business_date=None)
        self.profile = Path("profiles/fx_spot_demo")

    # 將情境異動排入佇列，每次建立新連線後都要重新套用。
    def update(self, sql):
        self.changes.append(sql)

    # 先由正式連線流程建立示範表，再於同一工作階段注入測試情境。
    def open_session(self, config):
        db = connect(config)
        try:
            with db.cursor() as cursor:
                for stmt in self.changes:
                    cursor.execute(stmt)
        except Exception:
            db.close()
            raise
        return db

    # 要求本輪產生新報告，避免舊快取使測試誤判成功。
    def report(self, target=None):
        if target:
            self.args.mode,self.args.target = "discover",target
        result = run(self.args)
        self.assertEqual(result["status"],"COMPLETED")
        return json.loads(Path(result["report"]).read_bytes())

    # 換批須產生新識別碼，日終延遲須跨午夜計算秒數。
    def test_p01(self):
        a = self.report()
        self.update("UPDATE #feeds SET batch='B2'")
        b = self.report()
        self.assertNotEqual(a["id"],b["id"])
        self.args.window="eod"
        self.assertEqual(self.report()["summary"]["delay_seconds"]["demo_close"],360)

    # 同版本可重用報告，SQL 或修訂變更須重算，固定母體與種子應保留樣本。
    def test_p02(self):
        a = self.report()
        self.assertEqual(run(self.args)["status"],"SKIPPED")
        with (self.profile/"candidate.sql").open("a") as f:
            f.write("-- changed")
        self.assertEqual(a["summary"]["sample_ref"],self.report()["summary"]["sample_ref"])
        self.update("UPDATE #feeds SET revision=2")
        self.report()

    # 讀取期間切批不得發布報告，來源未完成則等待。
    def test_p03(self):
        with patch.object(Reader,"versions",side_effect=[[{"feed":"x"}],[]]):
            self.assertRaises(Waiting,run,self.args)
        self.assertFalse(list(Path("var/mssql").glob("*/report.json")))
        self.update("UPDATE #feeds SET status='PENDING'")
        self.assertRaises(Waiting,run,self.args)

    # 即使兩個來源都成功，截止時間不同仍須等待。
    def test_p04(self):
        self.update("""INSERT INTO #feeds SELECT window_name,business_date,'extra','X',revision,
                    cutoff,completed_at,status,filter_version,static_version,scheduled_at
                    FROM #feeds WHERE window_name='intraday'""")
        p = self.profile/"config.toml"
        p.write_text(p.read_text().replace('["demo_day"]','["demo_day","extra"]'))
        self.report()
        self.update("UPDATE #feeds SET cutoff='2026-12-18T10:30:00' WHERE feed='extra'")
        self.assertRaises(Waiting,run,self.args)

    # 少數方向應被抽中，母體不存在的幣別組合則列為缺口。
    def test_p05(self):
        self.update("UPDATE #trades SET direction='BUY' WHERE trade_key!='0080'")
        gaps = self.report()["coverage"]
        self.assertEqual(gaps["direction"],[])
        self.assertEqual(gaps["pair"],["GBPUSD"])

    # 同時覆蓋列數與欄位差異，確認報告使用交易別名。
    def test_p06_p07_p12(self):
        issues = self.report()["details"]
        self.assertTrue({"MISSING","ADDED","DUPLICATE_CANDIDATE","DIRECTION","SIGN",
                         "EXPECTED","FORMAT","ABSENCE_UNRESOLVED"} <= issues.keys())
        self.assertEqual(issues["MISSING"]["row"]["examples"][0][0],"T")

    # 方向欄位應優於每筆都改變的流水號。
    def test_p08(self):
        rows = self.report("BUY_SELL")["details"]["candidates"]
        self.assertEqual(rows[0]["field"],"flag")
        self.assertEqual(rows[1]["score"],0)

    # 同源答案與完全缺少標籤須分開揭露。
    def test_p09(self):
        p = self.profile/"config.toml"
        p.write_text(p.read_text().replace("INDEPENDENT","SAME_SOURCE"))
        self.assertEqual(self.report("BUY_SELL")["details"]["source"],"SAME_SOURCE")
        self.update("UPDATE #trades SET direction=NULL; UPDATE #feeds SET revision=2")
        self.assertEqual(self.report()["details"]["source"],"UNLABELED")

    # 缺乏篩選版本只標記未知，有明確證據才歸因於關聯排除。
    def test_p10(self):
        self.update("UPDATE #feeds SET filter_version=NULL")
        self.assertTrue(self.report()["coverage"]["unknown_filter"])
        k = ("01",1)
        issues = compare({k:{"absence_reason":"JOIN_EXCLUDED"}},([],[]),([],[]),
                         {"max_examples":1},{k:"T1"})
        self.assertIn("JOIN_EXCLUDED",issues)

    # 發布失敗後重跑須能產生報告，成功後才能重用。
    def test_p11(self):
        with patch("mse.runtime.runner.publish",side_effect=OSError):
            self.assertRaises(OSError,run,self.args)
        self.report()
        self.assertEqual(run(self.args)["status"],"SKIPPED")

    # 日內不依賴日終來源，主檔單獨改版仍應被偵測。
    def test_p13_p14(self):
        self.update("DELETE FROM #feeds WHERE window_name='eod'")
        self.report()
        self.update("UPDATE #feeds SET static_version='S2'")
        self.assertTrue(self.report()["summary"]["static_changed"])

    def test_empty(self):
        self.update("DELETE FROM #trades")
        self.assertRaisesRegex(Blocked,"ABSENCE_UNRESOLVED",run,self.args)

    def test_values(self):
        for target,field in [("AMOUNT","principal"),("RATE","price"),("DATE","delivery")]:
            self.assertEqual(self.report(target)["details"]["candidates"][0]["field"],field)


    # 只在暫存副本中同步兩版 SQL 與核准摘要，同時檢查過期日誌清理。
    def test_match_and_cleanup(self):
        old = Path("var/mssql/logs/mse-2000-01-01.log")
        old.parent.mkdir(parents=True)
        old.touch()
        sql = (self.profile/"baseline.sql").read_text().split(" AND trade_key NOT")[0]
        for name in ["baseline","candidate"]:
            (self.profile/(name+".sql")).write_text(sql)
        p = self.profile/"config.toml"
        original = tomllib.loads(p.read_text())["approved_hash"]
        p.write_text(p.read_text().replace(original,hashlib.sha256(sql.encode()).hexdigest()))
        self.assertEqual(self.report()["result"],"MATCH_ON_SAMPLE")
        self.assertFalse(old.exists())

    def test_corrupt_cache(self):
        self.report()
        next(Path("var/mssql").glob("*/report.html")).write_text("partial")
        self.assertRaises(Blocked,run,self.args)



    # 製造兩個完全相同的候選欄位，確認第一名不被當成唯一解。
    def test_tied_candidates(self):
        self.update("UPDATE #trades SET serial=flag")
        result = self.report("BUY_SELL")["details"]
        self.assertTrue(result["unresolved"])
        self.assertEqual(result["candidates"][1]["score"],1)


    # 無主檔版本時等待，版本已知但交易關聯有疑義時揭露缺口。
    def test_static_missing(self):
        p = self.profile/"config.toml"
        p.write_text("requires_static=true\n"+p.read_text())
        self.update("UPDATE #feeds SET static_version=NULL")
        self.assertRaises(Waiting,run,self.args)
        self.update("UPDATE #feeds SET static_version='v1'")
        self.assertTrue(self.report()["coverage"]["static_issues"])


# 使用獨立設定副本與替身驅動程式，避免依賴本機資料庫狀態。
class Offline(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        shutil.copytree("profiles/fx_spot_demo",Path(tmp.name)/"profiles/fx_spot_demo")
        self.addCleanup(os.chdir,Path.cwd())
        os.chdir(tmp.name)
        self.addCleanup(logging.basicConfig,force=True,handlers=[])
        self.profile = Path("profiles/fx_spot_demo")
        self.args = Namespace(profile="fx_spot_demo",mode="regression",target=None,
                              window="intraday",business_date=None)

    def test_types(self):
        c = {"numeric":["n"],"direction_field":"d","allowed":[],"tolerance":"0.001"}
        self.assertEqual(classify("n","1.0001","1",{},c),"TOLERATED")
        self.assertEqual(classify("s","01","1",{},c),"STRING")
        self.assertEqual(classify("s",None,"",{},c),"NULL")

    def test_odbc(self):
        from unittest.mock import MagicMock
        from mse.source.reader import connect
        driver = MagicMock()
        cfg = dict(driver="odbc",dsn="test",timeout_seconds=10,row_limit=5,
                   feeds={"intraday":["demo_day"]})
        self.assertRaises(Blocked,connect,cfg)
        cfg["approved_stable_read"] = True
        with patch.dict("sys.modules",{"pyodbc":driver}):
            db = connect(cfg)
            driver.connect.assert_called_once_with("DSN=test;ApplicationIntent=ReadOnly",
                                                   timeout=10,autocommit=True)
            cursor = db.cursor.return_value
            cursor.description = [("trade_key",),("version_no",)]
            cursor.fetchmany.return_value = [("001",1)]
            sql = "SELECT trade_key,version_no FROM demo WHERE w=? AND d=? AND ({keys})"
            Reader(db,cfg,{"raw":sql},self.args).query("raw",[("001",1)])
            statement, params = cursor.execute.call_args.args
            self.assertNotIn("001",statement)
            self.assertEqual(params[-2:],["001",1])

    def test_concurrent(self):
        with locked(Path("var/mssql")):
            self.assertRaises(Waiting,run,self.args)

    def test_readonly(self):
        (self.profile/"pool.sql").write_text("DELETE FROM #trades WHERE window_name=? AND business_date=?")
        self.assertRaises(Blocked,run,self.args)


    def test_baseline_guard(self):
        (self.profile/"baseline.sql").write_text("SELECT 1")
        self.assertRaisesRegex(Blocked,"UNAPPROVED_BASELINE",run,self.args)

    def test_missing_credentials(self):
        from unittest.mock import MagicMock
        driver = MagicMock()
        cfg = tomllib.loads((self.profile/"config.toml").read_text())
        with patch.dict("sys.modules", {"pymssql": driver}), patch.dict(os.environ, clear=True):
            self.assertRaisesRegex(Blocked, "MSSQL_CREDENTIALS_REQUIRED", connect, cfg)
            driver.connect.assert_not_called()

    def test_demo_failure_closes_connection(self):
        from unittest.mock import MagicMock
        from secrets import token_hex
        driver = MagicMock()
        cfg = tomllib.loads((self.profile/"config.toml").read_text())
        with patch.dict("sys.modules", {"pymssql": driver}), \
                patch.dict(os.environ, MSE_USER=token_hex(), MSE_PASSWORD=token_hex()), \
                patch("mse.source.reader.create", side_effect=RuntimeError):
            self.assertRaises(RuntimeError, connect, cfg)
            driver.connect.return_value.close.assert_called_once_with()

    def test_pymssql_parameters(self):
        from unittest.mock import MagicMock
        db = MagicMock()
        cfg = tomllib.loads((self.profile/"config.toml").read_text())
        sql = {"raw":(self.profile/"raw.sql").read_text()}
        cursor = db.cursor.return_value
        cursor.description = [("trade_key",),("version_no",)]
        cursor.fetchmany.return_value = [("0001",1)]
        Reader(db,cfg,sql,self.args).query("raw",[("0001",1)])
        stmt, params = cursor.execute.call_args.args
        self.assertEqual(stmt.count("%s"),4)
        self.assertEqual(params[-2:],("0001",1))
        self.assertNotIn("0001",stmt)

    # 固定交易版本，只改主檔版本，驗證快取會失效。
    def test_cache(self):
        from unittest.mock import MagicMock
        feed = dict(feed="demo_day",static_version="1",filter_version="F")
        row = dict(trade_key="0001",version_no=1,priority=0,pair="EURUSD",direction="BUY")
        def query(name,*args):
            return list(row),[row]
        with patch("mse.runtime.runner.connect",return_value=MagicMock()), \
                patch.object(Reader,"versions",return_value=[feed]), \
                patch.object(Reader,"query",side_effect=query):
            self.assertEqual(run(self.args)["result"],"MATCH_ON_SAMPLE")
            self.assertEqual(run(self.args)["status"],"SKIPPED")
            feed["static_version"]="2"
            self.assertEqual(run(self.args)["status"],"COMPLETED")
