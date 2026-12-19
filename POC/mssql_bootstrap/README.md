# MSSQL 工具庫與字典庫安裝

初次部署請先閱讀 [環境重建 SOP](REBUILD_SOP.md)，內含前置檢查、完整指令、驗收與故障排除。

單獨複製本資料夾即可部署。伺服器端只需已啟用 TCP 的 SQL Server。可在另一台可連線的管理端使用 Python 3.12 和 pymssql，不需要 POC、Docker 或既有業務資料庫。使用具備建立資料庫權限的 SQL 登入，若資料庫已存在，需有建立 mse 結構描述及資料表、讀取中繼資料及讀寫字典項目的權限。請使用專屬資料庫，勿指向 TSP。

先在 config.toml 設定主機、連接埠、資料庫名稱、逾時秒數與日誌目錄及保存天數。庫名限英數及底線，首字不可為數字。從本目錄執行以下 Bash 命令，亦可由部署系統直接注入兩個環境變數。

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
(
  read -rp 'SQL 登入名稱 ' MSE_USER
  read -rsp '密碼 ' MSE_PASSWORD
  echo
  export MSE_USER MSE_PASSWORD
  .venv/bin/python bootstrap.py && .venv/bin/python bootstrap.py --check
)
```

預設建立兩個資料庫及各自的 mse schema。

| 資料庫 | 資料表 | 用途 |
|---|---|---|
| MSE_Tools | AnalysisRun、FeedVersion | 分析狀態、報告位置與批次版本 |
| MSE_Tools | RegressionFinding、DiscoveryCandidate | 差異統計及探索排名 |
| MSE_Dictionary | SourceObject、SourceColumn | 來源物件與欄位中繼資料 |
| MSE_Dictionary | BusinessTerm、FieldMapping | 業務詞彙及待審核欄位對應 |

重跑只補缺少的物件和四個業務詞彙，不覆寫既有詞彙。每庫的建表及初始化各用一筆交易，建庫本身獨立提交。失敗時保留已建資料庫及已完成的另一庫，修正後可重跑。請依序部署，避免同時安裝。

單獨執行 `bootstrap.py --check` 只讀取資料庫，檢查必要資料表、欄名、基本型別、字串長度、可空性和預設詞彙。未比對所有約束或 decimal 精度。成功回傳 0，失敗回傳 1。結構衝突須由 DBA 評估遷移，不自動刪表。日誌預設存於 var/logs，每次啟動依最後修改時間清除過期部署日誌。

現有 POC 仍使用原有檔案狀態與報告。安裝不匯入真實 Murex 結構、不核准候選欄位，也不變更分析程式的資料來源。

## SQL 維護說明

bootstrap.py 按獨立一行的 GO 切分 tools.sql 和 dictionary.sql，逐段辨認 CREATE TABLE。每段首行及欄位格式是檢查程式的輸入。請將說明保留在本節，避免插入註解行而破壞解析。

- tools.sql 先建 AnalysisRun，每個 run_id 一筆。FeedVersion 按來源、RegressionFinding 按類別與欄位、DiscoveryCandidate 按排名分別記錄同次分析的明細。三者均以 run_id 連回主表。排名從一開始，涵蓋率以零到一的比例儲存。
- dictionary.sql 的 SourceObject 以來源、schema 與物件名稱識別。SourceColumn 的欄名只在所屬物件內唯一。FieldMapping 以 profile、詞彙代碼與欄位識別碼為複合鍵，允許同一詞彙保留多筆候選，新增時預設未核准。
- 若新增外鍵，請保持被參照的表先建立。修改欄位格式時同步檢查 ensure_table 的解析及測試案例。
