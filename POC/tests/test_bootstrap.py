# 以模擬游標驗證部署的保護條件，單元測試無須建立實際資料庫。
import unittest
from unittest.mock import MagicMock

from mssql_bootstrap.bootstrap import databases, ensure_table, install


class BootstrapTests(unittest.TestCase):
    # 名稱檢查須涵蓋大小寫不同的系統庫、重名、非法字元及長度上限。
    def test_database_names(self):
        for name in ("master", "TempDB", "Tools", "a]; DROP", "x" * 129):
            with self.subTest(name=name), self.assertRaises(ValueError):
                databases(dict(tools_database="tools", dictionary_database=name))

    # 唯讀檢查只應切到 master 並查詢庫名，缺庫即停止。
    def test_missing_database_check_only(self):
        cur = MagicMock()
        cur.fetchone.return_value = (None,)
        with self.assertRaisesRegex(ValueError, "缺少資料庫"):
            install(cur, "tools", "Tools", True)
        self.assertEqual(cur.execute.call_count, 2)

    # sys.columns 的 nvarchar 長度以位元組回報，須與宣告長度換算後比較。
    def test_incompatible_column(self):
        cur = MagicMock()
        cur.fetchall.return_value = [("name", "nvarchar", 20, False)]
        with self.assertRaisesRegex(ValueError, "欄位不相容"):
            ensure_table(cur, "CREATE TABLE mse.Sample (\n    name nvarchar(20) NOT NULL\n)", False)

    # 模擬既有表缺少必要欄位，確認失敗路徑會嘗試回滾尚未結束的交易。
    def test_rollback(self):
        cur = MagicMock()
        cur.fetchall.return_value = []
        with self.assertRaisesRegex(ValueError, "欄位不相容"):
            install(cur, "tools", "Tools", False)
        cur.execute.assert_called_with("IF @@TRANCOUNT > 0 ROLLBACK")
