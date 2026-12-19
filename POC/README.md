# Murex Schema Explorer POC v0.2.1

初次部署請先閱讀 [環境重建 SOP](mssql_bootstrap/REBUILD_SOP.md)，依現有環境選擇安裝步驟。

以一筆交易版本一列的 FX Spot 為範圍。所有示範表、資料、時間、代碼及 SQL 都是合成的。原始設計見 [可行性文件](Murex_TSP_POC_Feasibility_v0.2.1.md)。

## 永久資料庫安裝

請參閱 [獨立 MSSQL 安裝指南](mssql_bootstrap/README.md)。工具庫與字典庫可在空白 SQL Server 上建立，與下方暫存表示範分開執行。

## 在 POC 目錄執行

在 Linux 主機端執行 `./scripts/mssql/verify.sh`。需要 Python 3.12、uv、可連線的 SQL Server 與具 tempdb 暫存表權限的測試帳號。預設位置為 127.0.0.1:1433，可調整 profiles/fx_spot_demo/config.toml。腳本檢查 TCP、建立 .venv、安裝 pymssql、互動讀取帳密，查詢 SQL Server 版本並依 demo_expected_rows 驗證 160 筆合成交易，再執行整合測試與三個分析命令。任一步驟失敗即停止。

本機示範每次連線在 SQL Server 建立 #feeds 和 #trades，斷線即釋放。測試只修改該工作階段的暫存資料。資料集固定為 2026-12-18。獨立執行時需在本機安全提供 MSE_USER 與 MSE_PASSWORD 環境變數。單元測試不需要帳密，整合測試必須明確啟用。

```bash
python3.12 -m unittest discover -s tests -v
MSE_INTEGRATION=1 .venv/bin/python -m unittest discover -s tests -v
.venv/bin/python -m mse run --profile fx_spot_demo --mode regression --window intraday
.venv/bin/python -m mse run --profile fx_spot_demo --mode discover --target BUY_SELL --window intraday
.venv/bin/python -m mse run --profile fx_spot_demo --mode regression --window eod --business-date 2026-12-18
```

探索也支援 AMOUNT、RATE、DATE。若已在虛擬環境安裝專案，可用 mse 取代 python3.12 -m mse。設定與 SQL 路徑相對於工作目錄。請讓外部排程在作業完成時呼叫同一命令，或定期呼叫以檢查狀態。日終必填業務日。示範日內沿用 demo_date，正式日內預設主機日期，跨日請明確傳入業務日。

- mse/source 管理合成資料、MSSQL 連線、ODBC 與作業狀態。
- mse/analysis 分開管理抽樣、回歸及欄位探索。
- mse/runtime 負責執行鎖、重試、狀態、Log 與報告。
- profiles/fx_spot_demo 集中設定、來源查詢與比較模板。
- tests 在暫存目錄重建資料，不修改示範庫。
- var/mssql 存放執行資料。每日 Log 於啟動時依 log_retention_days 清理，報告和 本機版本索引請依保存政策管理。使用受控本機目錄，限授權使用者存取。

## 如何解讀結果

標準輸出為 JSON。結束碼 0 表示 COMPLETED 或 SKIPPED，排程仍需判讀 result。2 表示 WAITING 或 BLOCKED，1 表示 ERROR。參數錯誤由 argparse 回傳 2。開啟回傳路徑旁的 report.html 可看表格。報告使用 T001 等別名，依同版母體與種子重建順序。報告先驗證再以目錄更名發布，若發布後狀態寫入失敗，重跑會查驗既有檔案並補登。校驗失敗應先調查並隔離損壞目錄。

所有結果均為 SAMPLE_ONLY。MATCH_ON_SAMPLE 僅指已抽樣的兩版結果相符。DIFFERENCES 請優先查看漏單、重複、反號、方向與異常格式。EXPECTED 和 TOLERATED 單獨出現時不攔截。CANDIDATES_ONLY 只供調查。方向評分在訓練組分別建立異向及同向配對，各組內不重用，保留組按交易根鍵隔離。代碼頻數隱藏原值。SAME_SOURCE、UNLABELED、同分、樣本不足均需人工判讀。

## 行內接入契約

1. 在核准環境安裝 SQL Server ODBC Driver 並於 Python 3.12 虛擬環境執行 `python -m pip install '.[tsp]'`。設定只授予必要檢視表 SELECT 的 DSN，使用外部安全驗證。ApplicationIntent=ReadOnly 只是路由提示，唯讀權限必須由資料庫強制。只允許受控人員維護 profile 與 SQL。
2. 複製範例 profile 到新代號。移除 demo_date、demo_expected_rows、database，將 driver 設成 "odbc"，設定 dsn、獨立 output、feeds、規則與限額。必須先確認不可變批次或可信穩定窗口才設定 approved_stable_read=true。每個查詢使用獨立自動提交，未實作跨查詢快照。批號、修訂與主檔版本必須能反映所有變更。缺乏可靠證據時停止。不同截止時間一律等待。
3. 換成經審核的 T-SQL，取代暫存表範例。每份 SQL 前兩個 ? 依序為 window 與業務日。readiness.sql 只回報必要表，每個 feed 一列，欄位依 demo.sql 的 #feeds 定義，status 必須為 SUCCESS。時間用一致時區的 ISO 格式。cutoff 是共同有效截止，completed_at 是可查時間。scheduled_at 可省略。若需 Static 設 requires_static=true，來源須回傳 static_version 及母體欄位 static_matches。使用主檔版本或內容摘要與左連接，避免吞掉交易。沒有歷史版本時不能推論歷史名稱。
4. pool.sql 以交易鍵聯集加獨立應有清單產生唯一 trade_key、version_no。以 TOP ({limit}) 取有界母體，固定排序，priority=0 保留固定鍵與過往錯例，其他優先序由介面決定。回傳設定所用欄位，未知標籤用 NULL。禁止用待測方向代碼建立標籤或選樣。沒有獨立母體時設 independent_pool=false。僅有獨立證據時才回傳 absence_reason='JOIN_EXCLUDED'。
5. baseline.sql、candidate.sql、raw.sql 在最外層以 AND ({keys}) 限制鍵，保留原查詢運算範圍。輸出同名鍵，避免 DISTINCT 掩蓋問題。批次使用兩個參數乘以樣本數再加兩個時窗參數，確認驅動限制與查詢計畫。輸出欄位須事先核准。從已驗收 Git revision 取出 baseline.sql，填入 baseline_revision 及 approved_hash，後者是 UTF-8 文字統一 LF 並 strip() 後的 SHA-256 小寫十六進位。工具不會自動取得 Git 版本。
6. UAT 先驗證唯讀權限、實際批次時效、切批、覆寫、Filter、主檔、查詢計畫及負載，再啟用排程。未提供 SLA 時只顯示延遲秒數。

## 驗證紀錄與限制

2026-12-20 使用 Python 3.12.3、pymssql 2.4.8 與本機 SQL Server 16.0.4335.5 驗證 160 筆合成交易。9 項離線測試及 17 項整合測試全部通過。日內與日終回歸均偵測到預設差異，BUY_SELL 探索首位候選為 flag。三份 JSON 與 HTML 報告均通過校驗。以 verify.sh 成功結束及實際輸出的結果為準。舊版資料檔與報告保留在原位置，程式不再讀取。

未驗證行內來源、真實 SQL、效能、節省工時及五個獨立答案。主檔異動依版本摘要識別，無法自行判定哪家公司改名。未知版本暫停執行，未提供無版本單次探索、無標籤近鄰差異、全批控制總額、多腿交易或內建常駐排程。欄位結構比較涵蓋名稱與順序，未核對資料庫宣告型別和精度。正式推廣前仍須依可行性文件第 8 節驗收。
