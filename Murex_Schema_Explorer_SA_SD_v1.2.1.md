# Murex Schema Explorer｜Murex → TSP → Avaloq 需求、系統分析與設計規格書

**文件版本 v1.2.1 · 2026-12-19 · 繁體中文 · 開發規劃基線，待行內確認**

| 文件屬性 | 定義 |
|---|---|
| 交付用途 | 需求確認、工作拆分、程式開發、資料庫設計、測試驗收、維運及跨團隊／AI 交接 |
| 使用者 | Murex 介面開發與維運、SA、DBA、業務覆核人員、Avaloq 整合測試團隊 |
| 已選技術 | Python 主程式、TSP MS SQL 唯讀來源、Microsoft SQL Server 資料字典 |
| 最小可用版本 | CLI、Schema 同步、資料字典、交易比對、值搜尋、稽核及基本測試 |
| 適用範圍 | 目前六十多支介面 SQL（按實際執行端核對方言） 及其 .h 控制檔、.d 明細檔的開發與驗證 |
| 文件狀態 | 尚未取得實際 DDL、SQL、欄位規格、測試資料與部署權限。所有測試結果均為預期值，未在行內執行 |
| 變更原則 | 修改需求時同步更新對應的資料模型、介面、驗收案例與決策紀錄。文件版本和應用程式版本分開管理 |

> **接手後先完成一個問題。** 給定兩筆只改變買賣方向的 FX Spot 測試交易，工具應能列出變動的欄位、排除無關流水號、保留可能的方向代碼與金額正負號，再將有證據的定義寫入 SQL Server。之後另一位工程師應能從 Avaloq 欄位追溯到該定義及驗證案例。

## 導讀與章節索引

- [01　需求背景、成本與成功標準](#sec-01)
- [02　架構決策、角色與交付範圍](#sec-02)
- [03　金融資料語意與研究流程](#sec-03)
- [04　技術架構與專案分層](#sec-04)
- [05　SQL Server 資料模型與遷移設計](#sec-05)
- [06　TSP SQL Server Schema 同步與變更管理](#sec-06)
- [07　資料字典與研究證據](#sec-07)
- [08　交易差異分析、反向搜尋與代碼推導](#sec-08)
- [09　SQL 清冊、欄位血緣與影響分析](#sec-09)
- [10　Avaloq 映射、產檔與回歸驗證](#sec-10)
- [11　CLI、設定、報告及使用者操作](#sec-11)
- [12　安全、日誌與維運](#sec-12)
- [13　測試驗收與完成定義](#sec-13)
- [14　依序開發的工作清單](#sec-14)
- [15　未來發展與系統替換](#sec-15)
- [16　交接清單、待決事項與參考資料](#sec-16)

<a id="sec-01"></a>

## 01｜需求背景、成本與成功標準

### 1.1 現況 AS-IS

Murex Oracle DB 保存原始交易。既有 TSP 系統依資料需求安排 Murex → TSP 的資料傳送。部分資料有日內（Intraday）定時下載，另有日終（EOD）需即時回傳 TSP 的需求。TSP 的 Microsoft SQL Server 是報表直接來源。兩邊內容大致相同，但 TSP 可能只涵蓋部分資料表，抽取過程也可能套用 Filter。報表 SQL 直接查詢 TSP MS SQL，後續沿用既有 .h 控制檔、.d 明細檔及 FTP 交付 Avaloq 的流程。逐支確認介面排程、檔案契約與例外來源。

```mermaid
flowchart TD
    A[(Murex Oracle 原始資料)] --> B[依資料集執行日內或日終載入]
    B --> C[依表清單及可能的 Filter 載入]
    C --> D[(TSP MS SQL 報表來源)]
    D --> E[既有報表及介面 SQL]
    E --> F[產生 .h 與 .d]
    F --> G[既有 FTP 交付 Avaloq]
    D --> H[Python 唯讀探索與驗證]
    H --> I[(獨立的資料字典與證據)]
```

**TSP 表分類規則**　排程表只有 Intraday、EOD 兩類。同一份資料在同一營業日按需求下載多次，一律歸 Intraday。公司名稱等相對固定的 Static 資料是參照資料，不建立第三種定時作業。實際表名、Static 的維護方式和歷史保留能力待確認。

| 資料角色 | 選取原則 | 判讀限制 |
|---|---|---|
| Intraday | 在指定業務日使用符合時點且已完成的日內批次 | 多次下載不代表每個版本都會保留，不能只以日期去重 |
| EOD | 按業務日選取已確認完成的日終表，跨午夜仍依原交易日 | 不得將最後一次 Intraday 當成 EOD |
| Static 參照 | 介面需要時才依公司 ID 等穩定業務鍵查找；有有效期時依指定時點取值 | 不等待交易批號。若只保存現值，不可推定歷史名稱，缺漏或多筆命中應列例外 |

同一邏輯資料如另有日終版本，依已確認的實體表分別設定。不得由表名前綴、查詢時間或單次觀察自行推定。一張表的角色尚未確認時列待確認，不自動歸為 Static。

**本版修正**　每日一次的假設已撤銷。不同物件可依不同排程更新；日終即時是時效需求，尚未給定允許延遲，也未證實所有來源有即時串流或完整事件。執行時間、次數、交易日切換、全量或增量、Filter 與完成訊號均按來源確認。本工具不觸發上游作業。

**對試作的影響**　Python 直接以唯讀連線取樣，依已驗證參考結果自動配對、比對及輸出例外。操作員不必逐次挑交易或匯出 CSV。未取得獨立參考時只做探索，不能自動認定代碼意義。

開發人員收到 Avaloq 欄位需求後，先在多張表找候選欄位，再打開 Murex Client 比對交易。遇到代碼、ID、相反符號或版本差異時，往往要修改 SQL、重新產檔、上傳並等待對方回覆。錯誤來源可能位於交易選取、欄位語意、檔案格式或目的端驗證。現在容易把四類問題都留到最後一步才辨認。

### 1.2 目標 TO-BE

1. 將一次研究留下的技術資料、業務定義、反例與判斷依據保存下來。
2. 優先熟悉高頻資料表、關聯鍵、版本與事件，逐步建立商品知識。
3. 以控制變因、多樣本驗證及反向搜尋縮小候選範圍，降低人工逐欄檢查次數。
4. 修改 SQL 後先在本地驗證資料筆數、商業規則及檔案內容，再送 Avaloq UAT。
5. 讓下一位維護者能判斷舊規則是否仍有效、哪些 SQL 受影響、下一個測試該做什麼。

```mermaid
flowchart TD
    A[取得欄位需求] --> B[查詢已驗證定義]
    B --> C{適用商品與版本吻合}
    C -->|否| D[比對交易與查找候選]
    D --> E[補證據並覆核]
    E --> F[修改 SQL]
    C -->|是| F
    F --> G[本地資料與檔案回歸]
    G --> H{通過}
    H -->|否| F
    H -->|是| I[經既有流程進行 Avaloq UAT]
    I --> J[保存驗收結果與例外]
```

### 1.3 建議量測方式

先連續記錄 10 個相近複雜度的欄位需求，再用同商品、同類需求比較。下列目標供試行調整，未經實測或承諾。

| 指標 | 計算口徑 | 試行目標 |
|---|---|---|
| 欄位定位時間 | 開始研究至首個通過交叉驗證的候選，中位分鐘數 | 較基線減少 30% |
| 人工查畫面次數 | 每個欄位需求開啟不同交易的累計次數 | 較基線減少 30% |
| 反覆送測 | 每個需求首次送測後因資料問題重新上傳次數 | 分開統計格式與語意錯誤，逐月下降 |
| 映射覆蓋率 | 有效、已覆核且適用的必填映射數／規格必填欄位數 | 試點上線前 100% 或有正式例外 |
| 回歸偵測 | 人工植入且被偵測的缺陷數／植入總數 | 關鍵缺陷全數攔截 |
| 解析透明度 | 成功、部分、失敗、跳過數加總／清冊 SQL 數 | 100% 有交代，不將部分解析算成完整 |

空分母回報 N/A。另記錄等待外部回覆時間及實際工時，避免排程差異影響判讀。

### 1.4 範圍界線

- 本系統是開發與驗證工具。沿用既有 SQL、產檔、排程、傳輸與 Avaloq 驗收系統。
- 第一版只在核准 UAT 資料範圍讀取，允許以合成資料完全離線開發。不得在 Murex 或 TSP 來源資料庫新增物件或異動交易。
- 不自動改寫正式 SQL、不自動 FTP 上傳、不直接補送或改變正式排程水位。不依賴外部 AI、網際網路或 Client 畫面自動操作。
- 所有以 DEMO_ 開頭的物件、代碼 0/1、檔案長度與格式都是測試假設。不可複製到實際業務映射當成官方定義。

<a id="sec-02"></a>

## 02｜架構決策、角色與交付範圍

### 2.1 決策紀錄

| ID | 狀態 | 決策及原因 | 何時重評 |
|---|---|---|---|
| ADR-01 | 使用者指定 | Python 優先，縮短探索、分析、測試週期 | 正式部署遇到維運或執行環境限制 |
| ADR-02 | 採用基線 | SQL Server 保存有效知識與歷史，直接配合現有技術環境 | 尚未取得獨立資料庫或 Schema 時先用合成資料與記憶體測試替身 |
| ADR-03 | 採用基線 | Murex Oracle 為上游，TSP MS SQL 為報表與探索工具的直接查詢來源，Git 保管 SQL、遷移腳本、設定範本、測試 | Schema 或 Git 管理流程變更 |
| ADR-04 | 建議 | YAML 管參數、查詢設定與規則包。人工認定的欄位業務定義以 SQL Server 為準 | 如改採 Git 審查業務定義，需正式決定唯一寫入途徑與匯入衝突規則 |
| ADR-05 | 建議 | 第一版 CLI，擴充 Streamlit，真正多端共用時再建 FastAPI | 需多使用者、AD 集中授權或 C# 介面 |
| ADR-06 | 選配 | MCP 提供受限查詢，Skills 保存分析步驟 | 公司核准資料範圍、模型與權限後 |
| ADR-07 | 延後決定 | 推廣時可維持 Python、採用 C# 前端或分模組替換 | 用部署支援、效能及交接測試決定 |

歷次討論曾提出 SQLite、PostgreSQL、YAML 為主的方案。此文件依最新方向收斂到 SQL Server。Excel、Markdown、JSON 均是帶版本的輸出；如需回寫，先匯入暫存、產生差異、通過覆核後再入庫，避免雙重權威。

### 2.2 角色與責任（建議）

| 角色 | 可執行操作 | 應交付的證據 |
|---|---|---|
| 介面開發者 | 查詢、比對、登記假說、修改 Git 工作分支、執行回歸 | 交易案例參照、SQL 版本、反例、差異報告 |
| 業務／Murex 專家 | 核對畫面、方向、代碼、適用商品與有效期間 | 確認意見、文件章節或核准單號 |
| Avaloq 窗口 | 確認 .h/.d 規格及目的端入帳內容 | 規格版號、錯誤碼、驗收紀錄 |
| DBA | 建立 SQL Server 物件、最小權限、憑證、備份還原 | 權限矩陣及復原測試 |
| 維運 | 執行同步、檢視失敗、保留執行紀錄、回復舊版 | Run ID、錯誤代碼、處置紀錄 |
| 查詢者／AI | 讀取獲准的檢視表或受限工具 | 回答附定義 ID、範圍、狀態與證據 |

### 2.3 需求識別碼

| ID | 優先 | 功能與最低交付條件 | 驗收案例 |
|---|---|---|---|
| FR-01 | P0 | 組態、環境辨識、唯讀來源與目的端權限檢查 | AT-01～02 |
| FR-02 | P0 | 同步限定範圍的 TSP SQL Server Schema，預覽新增、變更、缺失 | AT-03～05 |
| FR-03 | P0 | 查詢及維護欄位、代碼、關聯、佐證、版本與審核 | AT-06～08 |
| FR-04 | P0 | 依交易、版本及子項粒度執行差異分析 | AT-09～12 |
| FR-05 | P0 | 在限定交易集反查資料值並標示轉換 | AT-13～14 |
| FR-06 | P0 | 批次狀態、可追溯錯誤、遮罩及保留 | AT-02、15 |
| FR-07 | P1 | 解析既有 SQL、追溯依賴、分類未解析項 | AT-16～18 |
| FR-08 | P1 | 多樣本代碼推導、衝突清單及交叉驗證 | AT-19 |
| FR-09 | P1 | 建立 Avaloq 欄位對應、多來源、常數與規則 | AT-20 |
| FR-10 | P1 | 產檔前後回歸、.h/.d 契約、事件選取與 UAT 紀錄 | AT-21～25、34～35 |
| FR-11 | P1 | 匯出文件及查詢畫面 | AT-26 |
| FR-12 | P2 | API、MCP、企業部署與替換相容性 | AT-27～28 |
| FR-13 | P0 | TSP 批次有效性、時間與表覆蓋、篩選證據、兩庫隔離 | AT-29～33 |
| FR-14 | P1 | 區分上游抽取與下游過濾，限制逐事件驗收及跨層追溯 | AT-34～35 |
| FR-15 | P0 | 分時排程、逐表版本相容、修訂、跳過與失敗復原 | AT-36～38、42～43 |
| FR-16 | P0 | 唯讀自動取樣、控制組比對、反查、例外報告 | AT-39～41 |

P0 先完成 FX Spot 的完整研究流程。P1 分批擴充，不以完成全部商品作為開始使用 P0 的前提。P2 需先有穩定使用者及服務需求。

<a id="sec-03"></a>

## 03｜金融資料語意與研究流程

### 3.1 每次開始前填寫的問題單

| 要問的問題 | 示例答案或待確認項 |
|---|---|
| Avaloq 要求的業務概念？ | 銀行對基準幣的買賣方向，或客戶方向？請窗口核對 |
| 一列代表什麼？ | 每交易、每版本、每事件、每 Leg、每現金流或每交割指示 |
| 要採用哪個時間點？ | Booking、授權、事件產生、批次截止、日終快照 |
| 哪個來源可佐證？ | Client 位置、MxML 路徑、Datamart Feeder、既有核准報表、顧問單號 |
| 哪些案例能排除錯誤欄位？ | 反向交易、交叉幣別、跨假日、修改後取消、內部交易 |
| 值不合法時怎麼辦？ | 停止該案例並標明原因，禁止將未知方向默認成 SELL |

### 3.2 學習次序

先從現有 SQL 統計常用資料表，依「識別交易 → 版本與授權 → 事件 → 商品分類 → Portfolio／交易對手 → 金額與方向 → Leg → Cashflow → Settlement → UDF／歷史」建立關係。商品從 FX Spot 開始，再選 Forward、Swap、NDF、FX Option、IRS／CCS 中實際有介面者。每新增一種商品，重驗共用規則的適用範圍。

| 高風險概念 | 容易誤判 | 必備反例 |
|---|---|---|
| 方向 | 基準幣買入同時代表報價幣賣出，對手觀點相反 | 同幣對買賣各一筆，再換幣對與交易對手 |
| 金額 | 正負號、名目本金、付款方向與幣別不同 | 正負值、兩腳不同幣別、不同小數位 |
| 交易版本 | 最大版號可能尚未授權或已取消 | V1 有效、V2 待核、V3 取消分別對照 |
| 事件 | 最新狀態不能還原同一小時內每個事件 | 同時段新增、兩次修改及取消 |
| 日期 | Trade、Value、Settlement、Payment、Maturity、Booking 日期常碰巧相同 | 跨月底、非營業日、遠期交割、不同時區 |
| 關聯主檔 | 顯示名稱與內部 ID、外部代碼、歷史有效值不同 | 同名不同 ID、代碼改名、有效日期切換 |
| 多對多 | 同時 Join 兩腿與六筆現金流可能產生十二筆 | 輸出筆數及每幣別加總對帳，不用 DISTINCT 消除症狀 |

### 3.3 取得對照資料的優先順序

1. 向內部維護團隊取得對應版本的 Data Dictionary、事件與版本模型、列舉值、交易物件關係、升級異動表及核准的查詢途徑。
2. 查看已驗收的同商品 SQL、既有報表、DWH／Datamart Feeder、Simulation View 及 MxML 轉換設定。相同運算式只能當線索。
3. 若允許匯出，以同交易、同版本、同估值／擷取時間的 Client、XML、報表做比對。保存來源參照及路徑；不同時間點先標記不可比。
4. 找不到可靠定義時在 UAT 進行控制變因實驗。不得用正式交易試改，不假設可從公開網路取得內部代碼說明。
5. 將對照結果與反例交由懂該商品者確認。驗收時另核對 Avaloq 匯入後的業務值。

### 3.4 可重現試點

以下資料採虛構格式。DEMO_TRADE 的鍵為 (trade_key, ver)，全部處於相同授權狀態。金額代表示例銀行端 USD 主幣現金流，非通用報價規則。

| trade_key | ver | portfolio | direction_ui | flag | qty | rate | mark |
|---|---:|---|---|---|---:|---:|---|
| A01 | 1 | BOOK_A | BUY | 0 | 1234567 | 32.5678 | X927 |
| A02 | 1 | BOOK_A | SELL | 1 | -1234567 | 32.5678 | X927 |
| B01 | 1 | BOOK_B | BUY | 0 | 1234567 | 32.5678 | X927 |
| B02 | 1 | BOOK_B | SELL | 1 | -1234567 | 32.5678 | X927 |

direction_ui 存於獨立的標註資料，不當作 TSP 候選欄。A01/A02 提出方向假說，B01/B02 作未參與推導的反證組，A01/B01 驗證 Portfolio 變動。A01/A02 應只報 flag、qty 兩個值差異及交易鍵配對資訊。若只變更交易編號就全部變成新增與刪除，代表比對鍵設計錯誤。

此四筆只驗證工具流程，樣本不足以認定真實交易規則。擴充時加入反向報價、非標準交割、不同方向的其他商品和未知代碼。

<a id="sec-04"></a>

## 04｜技術架構與專案分層

```mermaid
flowchart TD
    A[CLI 或後續 UI] --> B[應用服務]
    Z[後續 API 或 MCP] --> B
    B --> C[配對與差異分析]
    B --> D[SQL 解析及檔案驗證]
    B --> E[資料存取介面]
    E --> F[(TSP MS SQL UAT 唯讀)]
    E --> G[(資料字典 SQL Server 讀寫)]
    D --> H[隔離的測試檔案目錄]
    B --> I[遮罩後報告及稽核]
```

### 4.1 元件選擇

| 元件 | 初始選擇 | 實施原則 |
|---|---|---|
| Python | 建議 3.12 或 3.13，實際擇一做 CI | 對齊行內支援的 OS、CPU 架構、套件來源及驅動，測通前不鎖定版本 |
| TSP 讀取 | T-SQL、唯讀 SQL Server 連線 | POC 不依賴 Oracle 帳號、Client 或 Driver。Oracle 原始結構只由有依據的上游對照補充 |
| SQL Server | 既有核准 ODBC Driver 配 pyodbc，或官方 mssql-python | 先完成連線、Unicode、Decimal、交易回滾、逾時、批次效能試驗，再選單一實作 |
| 運算 | 標準函式庫 Decimal、datetime、dataclasses | 大量分組可用 pandas，實測瓶頸才引入 Polars；禁止金融數值默轉 float |
| 組態 | YAML、安全讀取、Pydantic 或同等驗證 | 禁止未知參數、錯誤型別及空白環境值 |
| 分析 | SQLGlot、選配 NetworkX | 先試解析行內 T-SQL 特殊語法及巢狀查詢 |
| 報表 | openpyxl、Jinja2、JSON | 一次擷取同一資料版本後產生不同格式 |
| 服務 | Streamlit、FastAPI、MCP SDK | 各自只轉譯參數和結果，共用應用服務 |
| 品質 | pytest、Ruff、mypy 或 Pyright | 固定版本與雜湊，提交鎖定檔，離線安裝演練 |

優先沿用既有 AD 整合驗證與可信任 TLS 憑證。互動登入可用不代表排程服務身分相同，兩者各做一次權限試驗。不得以停用憑證檢查解決連線問題。

### 4.2 建議目錄與相依方向

| 路徑 | 責任 |
|---|---|
| `pyproject.toml`、鎖定檔 | 版本、CLI entry point、測試及檢查工具 |
| `config/*.example.yaml` | 不含密碼的組態範本、允許清單、比較規則 |
| `src/mse/domain/` | TradeRef、ColumnRef、CodeRule、Difference、Mapping、規則驗證 |
| `src/mse/services/` | schema_sync、dictionary、compare、search、lineage、regression、export |
| `src/mse/ports/` | MetadataReader、TradeReader、DictionaryStore、AuditSink、Clock 契約 |
| `src/mse/adapters/` | tsp_reader、dictionary_store、csv_reader、git_files、profile_loader、file_parser、report_writer |
| `src/mse/cli/` | 解析參數、呼叫服務、回傳機器可讀結果和 exit code |
| `src/mse/ui/`、`api/`、`mcp/` | P1/P2 再建。不得各自複製 SQL 或比較演算法 |
| `sql/tsp/`、`sql/dictionary/` | 獨立查詢模板，輸入綁定與輸出欄位契約 |
| `migrations/` | 順序編號、版本紀錄、驗證腳本及回復步驟 |
| `tests/{unit,integration,contract,regression}/` | 合成案例、測試替身、授權測試環境套件 |
| `reports/`、`logs/`、`local/` | 執行期目錄，排除於 Git。實際部署採受控儲存位置 |

依賴方向為入口 → 應用服務 → 領域與抽象介面。領域不得直接連 DB、讀設定檔或引用 Web 框架。介面層傳入經驗證的條件，資料存取層只實作已定義查詢。避免為尚未確定的 P2 功能建立空服務。

### 4.3 關鍵服務契約（設計草案）

```python
from typing import Protocol, Iterable, Mapping
from dataclasses import dataclass

@dataclass(frozen=True)
class TradeRef:
    key: str
    version: str
    dataset_id: str
    event: str | None = None

class TradeReader(Protocol):
    def read(self, profile: str, ref: TradeRef,
             limit: int) -> Iterable[Mapping[str, object]]: ...

class MetadataReader(Protocol):
    def columns(self, source_id: int, scope: str
                ) -> Iterable[Mapping[str, object]]: ...
```

| 服務 | 輸入 | 輸出及失敗原則 |
|---|---|---|
| SchemaSync.preview | source、scope、前次有效快照 | 差異、完整性、待覆核項；不改有效資料 |
| SchemaSync.publish | run_id、預期基準快照 | 新有效快照或衝突原因；同一 run 不重複發布 |
| Dictionary.propose／review | 定義、商品、版本、證據、預期 rowversion | 新版 ID；衝突時回傳目前版本供人工重整 |
| Compare.run | 左右 TradeRef、profile、規則版本 | 逐欄差異、未配對列、忽略清單、完整性 |
| Search.run | 已授權交易、型別、目標、模式 | 表、欄、匹配規則、候選排名、未搜尋範圍 |
| Lineage.parse | repo 內路徑、Git revision、來源快照 | 依賴、位置、未解析原因及影響程度 |
| Regression.run | suite、SQL 版本、檔案規格版、期望版 | 案例狀態、欄位差異、檔案檢查、阻擋原因 |

<a id="sec-05"></a>

## 05｜SQL Server 資料模型與遷移設計

以下為邏輯模型及建表要求，實作時由 DBA 依現行 SQL Server 版本審核 migration。表名採分 Schema 命名，取代討論初期 DD_TABLE、DD_COLUMN 等扁平名稱，不另建兩套。

### 5.0 TSP 與資料字典的責任分界

TSP 是既有報表來源，只查詢獲准物件。以下新增模型全部建立在工具自己的 SQL Server 資料庫或 DBA 核准的隔離 Schema。兩者使用獨立連線及權限，是否同一主機由 DBA 決定。禁止對 TSP 來源部署 migration。離線 POC 可先以受控 manifest 附帶同樣欄位。

| 字典庫物件 | 建議欄位 | 說明 |
|---|---|---|
| meta.TSP_DATASET | dataset_id、source_id、upstream_batch_ref、business_date、cutoff_at、completed_at、status、evidence_ref | 一次可識別的 TSP 載入。無上游批號可用內部 ID，保留上游欄位為空並標記佐證 |
| meta.TSP_COVERAGE | dataset_id、schema_name、object_name、load_status、as_of、filter_revision、evidence_ref | 記錄逐表覆蓋範圍、載入狀態、可用時點。未涵蓋物件也可登記 |
| dict.TSP_SOURCE_MAP | map_id、upstream_owner、upstream_object、upstream_column、tsp_column_id、transform、filter_ref、有效期、證據、覆核狀態 | 保存上游至 TSP 的映射，不確定時允許上游欄空白，不能靠同名自動核准 |
| audit.RUN_DATASET | run_id、dataset_id、role、schema_snapshot_id、read_at | 串接執行、資料批次與結構版本。明示歷史比較時可有左、右兩個角色 |

以上納入 002／003 遷移。已有部署另開後續遷移，避免改寫歷史。從 Avaloq 反查依序追到欄位規則、T-SQL 投影、TSP 物件、經證實的轉換與 Murex 欄位。沒有抽取文件時，血緣止於 TSP，顯示上游待確認。

### 5.0.1 分時作業與分析狀態（v1.2）

| 工具庫物件 | 最小資訊 | 約束 |
|---|---|---|
| meta.FEED_PROFILE | feed_id、作業識別、物件、INTRADAY／EOD、交易日曆、時區、增量模式、完成證據、Filter 版本、時效契約 | 按實體表選定一類排程；同一日內作業可有多個執行實例 |
| meta.STATIC_REFERENCE | 物件、關聯鍵、有效日規則、版本或內容摘要、讀取時間 | 只供參照，不建立 FEED_RUN |
| meta.FEED_RUN | feed_id、business_date、來源 run_ref、修訂序號、截止、完成時間、狀態、覆蓋證據 | 同日多批及同批更正須可區分；上游無批號時記核准的等效證據 |
| meta.DATASET_MEMBER | dataset_id、物件、feed_run_id 或 static_ref_id（二擇一）、有效時間或覆蓋區間 | dataset_id 表示本次分析所用的版本組合，允許多個來源批次 |
| audit.ANALYSIS_STATE | 任務、版本組合指紋、查詢版、規則版、狀態、結果參照、成功時間 | 同一分析鍵只發布一次。暫存及失敗不推進成功水位 |

以上屬工具端建議結構。POC 允許用受控本機狀態庫保存執行鍵和摘要，不寫 TSP，不要求先部署完整字典。

### 5.1 共通規則

- 代理鍵預設 bigint IDENTITY；另加自然鍵 UNIQUE 防重複。跨環境一律由 source_id 區分，不可只用表名及欄名當識別。
- 名稱用 nvarchar(128) 或依實際合法長度調整，路徑和原始運算式採 nvarchar(1024)／nvarchar(max)。長字串不直接當複合索引鍵，另存短 ID 與內容指紋。
- 使用 datetime2(3) 記 UTC，顯示時換算 Asia/Taipei。業務日期採 date，來源不含時區的時間值依 profile 解釋並保留原語意。
- 有效期採 [valid_from, valid_to)，NULL 結束日表示仍有效。版本標籤不得以字串大小比較推斷新舊，另設 release_id。
- 所有可變業務表含 created_by、created_at、updated_by、updated_at、rowversion。rowversion 用於樂觀鎖，不代表時間。歷程保留舊版、不硬刪。
- 代碼使用 Unicode 字串保留 00、01 與大小寫。未提供、明確 NULL、空值、空白字符分開記錄。上游抽取或 TSP 已無法區分的情況，標明限制。
- 數值欄依實體精度決定 decimal(p,s)。若來源超出目標範圍，保留規範化字串與原型別，禁止靜默截斷。
- 每筆推導結果追溯到 run_id、工具版、設定版、來源快照、輸入 SQL 或規格版。實際敏感值以核准參照取代。

### 5.2 實體結構與執行紀錄

下表首欄為建議物件。PK 表示主鍵，UQ 表示唯一限制，箭頭指外鍵或明確參照。

| 表 | 主鍵與唯一性 | 必要內容及用途 |
|---|---|---|
| meta.DATA_SOURCE | PK source_id，UQ source_code | environment、db_alias、owner_scope、mx_release、active_snapshot_id；不存密碼 |
| audit.RUN | PK run_id (uniqueidentifier) | operation、source_id、actor、status、started_at、ended_at、commit_id、config_hash、row_count、error_code |
| stg.COLUMN_IMPORT | PK run_id + owner + object_name + column_name | 來源型別、長度、精度、nullable、順序、註解、讀取批次 |
| meta.SNAPSHOT | PK snapshot_id，UQ run_id | source_id、scope_hash、base_snapshot_id、完整性、發布時間、計數 |
| meta.TABLE_DEFINITION | PK table_id，UQ source_id + owner + object_name | object_type、首次／末次可見快照、可見狀態；同名重建須檢查身分 |
| meta.COLUMN_DEFINITION | PK column_id，UQ table_id + column_name | 穩定欄位身分、首次／末次快照、可見狀態 |
| meta.COLUMN_SNAPSHOT | PK snapshot_id + column_id | position、data_type、data_length、char_length、char_used、precision、scale、nullable、comments、fingerprint |
| meta.KEY_MEMBER | PK snapshot_id + key_id + ordinal | key_kind、table_id、column_id、參照鍵、狀態；複合鍵按位置還原 |
| audit.CHANGE_LOG | PK change_id | entity_type、entity_id、old_revision、new_revision、actor、reason、run_id、created_at；只追加 |

每個 source 的有效快照涵蓋固定物件範圍。若 scope 改變，建立新基準並人工比對，不把舊範圍外物件大量標為消失。P0 可只擷取欄位與註解，沒有索引或約束權限要列出已略過項。

### 5.3 業務定義與證據

| 表 | 主鍵／外鍵 | 必要內容 |
|---|---|---|
| dict.TABLE_DESCRIPTION | definition_id → table_id | 中文／英文用途、category、data_grain、業務鍵、版本規則、review_status |
| dict.COLUMN_DESCRIPTION | definition_id → column_id | revision、product、perspective、business_name、description_zh、unit、client_path、xml_path、calculation_rule、level、status、release_id、有效期間 |
| dict.CODE_MAPPING | code_id → definition_id | raw_kind、code_value、label_zh、client_value、condition_key、level、status、有效期間 |
| dict.RELATIONSHIP | relation_id → 左右 table_id | join_type、cardinality、額外條件、商品、時點、置信等級、來源 SQL 參照 |
| dict.RELATION_MEMBER | relation_id + ordinal | left_column_id、right_column_id、operator；支援複合鍵 |
| dict.EVIDENCE | evidence_id | evidence_type、reference、sample_alias、observed_at、release_id、run_id、是否為反例、遮罩摘要 |
| dict.DEFINITION_EVIDENCE | definition_id + evidence_id | support／contradict、reason；代碼與關聯另建強型別連結表或共用可驗證的定義父表 |

每次核准須在同一交易內鎖定相同欄位、商品、觀察角度、版本及條件的規則集合，檢查有效期重疊與代碼衝突。若允許通用商品規則，須清楚指定適用優先序，出現同優先序衝突時回傳 AMBIGUOUS。只以單一唯一鍵不足以阻止日期區間交疊。

### 5.4 SQL 血緣、Avaloq 映射與回歸

| 表 | 主鍵／唯一性 | 資料內容 |
|---|---|---|
| lineage.SQL_DEFINITION | sql_id，UQ repo + logical_path | interface_code、product、owner、active、原始編碼 |
| lineage.SQL_REVISION | sql_revision_id，UQ sql_id + content_hash + parser_profile | git_commit、parser_version、snapshot_id、parse_status、warnings |
| lineage.SQL_TABLE_USAGE | usage_id | sql_revision_id、query_block、alias、table_id 可空、原始物件、resolution |
| lineage.SQL_COLUMN_USAGE | usage_id | sql_revision_id、column_id 可空、query_block、usage_type、alias、運算式位置、解析狀態 |
| lineage.EXPRESSION_EDGE | edge_id | 來源節點、目的節點、作用域、轉換式、位置、解析依據 |
| mapping.INTERFACE_SPEC | spec_id，UQ interface_code + revision | 商品、適用期間、傳送模式、.h/.d 格式、編碼、規格參照、審核狀態 |
| mapping.AVALOQ_FIELD | field_id，UQ spec_id + file_type + record_type + ordinal | name、type、start、width、length_unit、scale、required、null_rule、format、perspective |
| mapping.FIELD_RULE | rule_id → field_id、sql_revision_id | revision、source_kind、expression、transform、default_rule、review_status、有效期 |
| mapping.AVALOQ_SOURCE | rule_id + ordinal | column_id、definition_id、alias、來源角色、join_relation_id；多對一欄位逐一記錄 |
| test.TEST_CASE | case_id，UQ suite + case_code + revision | 前置條件、交易別名、時間點、輸入參照、預期版、重要度、核准者 |
| test.TEST_RESULT | run_id + case_id | sql_revision_id、spec_id、expectation_hash、狀態、筆數、耗時、報告位置 |
| test.DIFFERENCE | diff_id | run_id、case_id、row_alias、field_id、diff_type、遮罩後差異、severity |
| test.UAT_RESULT | uat_id | run_id、case_id、file_batch_ref、接收狀態、匯入狀態、業務核對結果、外部單號、回覆時間 |

常數欄位 source_kind=CONSTANT，允許沒有來源欄，但必填常數與規格依據。DERIVED 可有多個來源。篩選、Join 與輸出運算造成的影響要能分別追蹤。UAT 資料參照實際送測版本，避免舊版 PASS 被新版誤用。

```mermaid
erDiagram
    DATA_SOURCE ||--o{ TABLE_DEFINITION : owns
    TABLE_DEFINITION ||--o{ COLUMN_DEFINITION : contains
    COLUMN_DEFINITION ||--o{ COLUMN_SNAPSHOT : versions
    COLUMN_DEFINITION ||--o{ COLUMN_DESCRIPTION : explains
    COLUMN_DESCRIPTION ||--o{ CODE_MAPPING : decodes
    COLUMN_DEFINITION ||--o{ AVALOQ_SOURCE : supplies
    FIELD_RULE ||--o{ AVALOQ_SOURCE : uses
    AVALOQ_FIELD ||--o{ FIELD_RULE : defines
    SQL_REVISION ||--o{ FIELD_RULE : implements
```

### 5.5 查詢、索引與遷移順序

- `rpt.VW_COLUMN_DICTIONARY` 每筆為「一個欄位 × 一個生效業務定義」。無定義亦可查。代碼、使用次數與映射先各自彙總再 Join，避免倍增。
- `rpt.VW_FIELD_LINEAGE` 每列代表一個規格版本中一個目標欄位的一個來源。常數仍顯示。`rpt.VW_UNRESOLVED` 列出待核、衝突、缺失及解析失敗。
- 為 column_id + sql_revision_id、field_id + revision、run_id + status、source_id + operation + started_at 建索引，實測查詢計畫後調整。TSP 與字典庫的大小寫及 collation 差異須實測。
- 001 建 Schema、執行紀錄及 migration 歷史；002 建來源、暫存與快照；003 業務定義及證據；004 血緣；005 映射與測試；006 讀取 View 和角色授權。每一階段同步交付最小可用 View。
- 每個 migration 記版本、checksum、執行者、時間與結果。已部署腳本不可直接改寫。先用空 DB 和有舊資料的測試 DB 各跑一次，再做還原演練。

### 5.6 查詢用例

以下假設 004 已執行，僅列指定 SQL 版本中的直接參照。查完整影響需再展開 View、子查詢及未解析項目。使用 pyodbc 參數順序為 source_id、owner、表、欄、sql_revision_id。

```sql
SELECT DISTINCT s.logical_path, u.usage_type, u.query_block, u.resolution
FROM lineage.SQL_COLUMN_USAGE AS u
JOIN lineage.SQL_REVISION AS r ON r.sql_revision_id = u.sql_revision_id
JOIN lineage.SQL_DEFINITION AS s ON s.sql_id = r.sql_id
JOIN meta.COLUMN_DEFINITION AS c ON c.column_id = u.column_id
JOIN meta.TABLE_DEFINITION AS t ON t.table_id = c.table_id
WHERE t.source_id = ? AND t.[owner] = ?
  AND t.object_name = ? AND c.column_name = ?
  AND r.sql_revision_id = ?
ORDER BY s.logical_path, u.query_block;
```

<a id="sec-06"></a>

## 06｜TSP SQL Server Schema 同步與變更管理

### 6.1 擷取 TSP 可見結構

在 TSP 唯讀連線中以 sys.schemas、sys.objects、sys.columns、sys.types 取得表與檢視表欄位；另依權限讀取 sys.extended_properties、sys.indexes、sys.index_columns、sys.foreign_keys 和 sys.foreign_key_columns。來源若未複製註解、主鍵或外鍵，登錄 UNKNOWN，不能據此認定上游也沒有關聯。舊模型的 owner／owner_scope 在 TSP adapter 對應 SQL Server schema 名稱，另記 database，與 Oracle Owner 分開。

以下為 pyodbc 模板，依序綁定 schema、物件名稱。長度保留原始 bytes，另按型別處理 Unicode、MAX 及顯示寬度。

```sql
SELECT DB_NAME() AS database_name, s.name AS schema_name,
       o.name AS object_name, o.type AS object_type,
       c.column_id, c.name AS column_name, t.name AS data_type,
       c.max_length, c.precision, c.scale, c.is_nullable, c.collation_name
FROM sys.objects AS o
JOIN sys.schemas AS s ON s.schema_id = o.schema_id
JOIN sys.columns AS c ON c.object_id = o.object_id
JOIN sys.types AS t ON t.user_type_id = c.user_type_id
WHERE o.type IN ('U', 'V') AND s.name = ? AND o.name = ?
ORDER BY c.column_id;
```

資料工具只讀 TSP。以下「同步」均指將 TSP 結構中繼資料同步到字典庫，與依排程搬移交易的 TSP Dump 為兩個不同流程。

### 6.2 同步流程

1. 驗證設定、環境指紋、讀取權限、允許範圍及基準快照。為每次同步建立 run_id，防止同源並行發布。
2. 依允許清單抽取，不在 TSP 寫入任何控制表。每批僅將結構資訊寫入字典庫暫存區，記錄批次號與筆數。
3. 檢查重複自然鍵、缺失物件、欄位數異常、抽取中斷及權限變更。單一物件無權查看時標 PARTIAL，保留上次有效結果。
4. 計算技術屬性指紋，輸出 ADDED、TYPE_CHANGED、LENGTH_CHANGED、POSITION_CHANGED、COMMENT_CHANGED、MISSING、UNCHANGED。疑似改名只列候選，不繼承舊定義。
5. 預覽不更新有效指標。發布時在 SQL Server 本地交易中確認 base_snapshot_id 未被其他人更新，新增快照、標示需覆核項、更新 active_snapshot_id，提交後記成功。
6. 失敗時回滾發布交易，獨立記失敗狀態。若連線在提交時中斷，依 run_id 查詢發布狀態再決定是否重試。不可假設 TSP 與字典庫有共同交易。
7. 相同來源再次同步且內容不變，允許新增執行歷程，不能重複建立技術身分、覆寫證據或產生假異動。

### 6.3 判斷與處置

| 變更 | 動作 |
|---|---|
| 欄位新增 | 建 L0，出現在待研究清單 |
| 精度、型別、單位或字元長度改變 | 標記受影響定義及映射需重驗，列相依 SQL |
| 註解變更 | 保留人工說明，列差異供覆核 |
| 物件不可見 | 先排除權限、Synonym、範圍改變；不可直接刪除 |
| 確認移除 | 結束適用期間，歷史及對應證據仍可查 |
| 表被刪除後同名重建 | 檢查來源物件身分或 DBA 變更紀錄，需覆核後才沿用 |

### 6.4 日內及日終來源的可用性檢查

先依 profile 區分排程表與 Static 參照。僅對 Intraday、EOD 檢查批次。Static 如參與輸出，以同一份可核對的參照版本供新舊 SQL 比對，版本或相關內容改變時須重算受影響結果。每個作業分開記錄「預計執行、實際成功、資料涵蓋到何時」。日終時效從約定的日終事件到 TSP 可查時間計算；未取得 SLA 就只列耗時。不能只看日曆日期、MAX(交易日期) 或排程啟動。

- 單表按該表實際已發布版本查詢。多表依共同報表時點、有效日及各表覆蓋範圍判斷，批號相異可相容，相同也未必完整。靜態主檔可依有效期間使用。只在能重建歷史狀態時才回推共同時點。
- 日內表需確認各次下載採覆蓋、追加或增量，以及修訂識別方式。日內成功不等於日終完成。跨午夜仍保留來源交易日。同批修訂需重新計算。
- 完成訊號可觸發分析；否則由排程輕量查詢控制資訊。版本未變則跳過。讀取中來源更新時隔離本次結果，重新選取一致版本。失敗不推進水位。不可把多次增量當成彼此獨立的全量快照。

區分三種識別碼。dataset_id 代表交易資料版本，snapshot_id 代表資料結構版本，run_id 代表本工具一次執行。同日資料可能多次更新而結構不變；重跑分析也不代表 TSP 又完成一次 Dump。

1. 先取得報表要求的業務日、截止時間、必備表和產品範圍。向 TSP 取得既有批次控制表、排程紀錄或經確認的交付清單。這些都是候選證據，未假定現場有任何特定控制表。
2. 確認載入已完成、涵蓋指定時間和所需物件。業務日、來源截止、載入完成、工具讀取時間分開記錄。禁止僅用今天日期、最大交易日或資料筆數判定成功。
3. 在交易比較、搜尋與報表驗證前後核對批次。若 TSP 原地覆蓋且無版本欄，使用核准的穩定讀取窗口、同版匯出或可驗證的一致性機制。若載入中或讀取期間換批，丟棄混批結果並重讀。不可假設每張交易表都有 batch_id。
4. 缺少可靠證據時可做標明限制的探索，complete=false，正式回歸標 BLOCKED。若使用前一成功批次做歷史研究，必須明確選取、標示業務日且資料仍可取得，禁止靜默沿用舊資料。
5. 匯出及日誌記錄 dataset_id、來源截止、業務日、完成狀態、表覆蓋、篩選版本及證據參照。已知規則核對不適用或已過期時停止沿用結論。

| 狀況 | 結果碼 | 如何處理 |
|---|---|---|
| 載入尚未完成或失敗 | LOAD_NOT_READY | 顯示上游狀態，不把零筆當空批 |
| 交易晚於有效截止 | AFTER_CUTOFF | 等待涵蓋該交易的成功批次再核對 |
| 文件確認表不在抽取範圍 | TABLE_NOT_EXPORTED | 登記覆蓋缺口，請 TSP 團隊評估 |
| 看不到表但原因不明 | OBJECT_UNVERIFIED | 查權限、Schema、表名與清冊，不直接判定未抽取 |
| 已確認規則及交易條件符合排除條件 | FILTERED_CONFIRMED | 保存證據，若報表要求此資料則列需求落差 |
| 單筆不存在且篩選或版本未知 | ABSENCE_UNRESOLVED | 查交易鍵、狀態、時間、抽取與下游 SQL。不得推論未建單 |
| 所需物件版本不相容或不符時點 | MIXED_BATCH／STALE | 中止本次驗證，待符合共同時點契約再執行 |

**診斷範例**　假設某批來源截止 02:00、03:00 載入完成。02:30 新增的交易雖早於完成時間，仍晚於有效截止。若 10:00 查不到，應先查下一批覆蓋情形。以上時間純屬演練。若交易在截止前已存在但 TSP 原表有資料、報表 SQL 卻沒有，優先檢查報表 WHERE、INNER JOIN、版本和有效日期，將原因與上游 Filter 分開記錄。

<a id="sec-07"></a>

## 07｜資料字典與研究證據

### 7.1 三種獨立狀態

| 軸 | 狀態 | 用途 |
|---|---|---|
| 業務證據 | L0 未知、L1 推測、L2 觀察、L3 多組測試、L4 權威確認 | 判斷欄位定義的可靠度 |
| 版本治理 | DRAFT、IN_REVIEW、APPROVED、REJECTED、NEEDS_REVIEW、RETIRED | 判斷特定版本是否能用於正式映射 |
| 目的端驗證 | NOT_SENT、RECEIVED、IMPORTED、BUSINESS_PASS、FAILED | 分開記錄檔案接收、匯入與實際業務核對 |

L1 可由舊 SQL 解析產生。L2 需有同交易同版本對照。L3 要有控制組、不同商品條件或樣本外驗證且無未處理反例。L4 須記錄相符版本的規格、原廠或具權責業務覆核證據。若只有正式規格尚未實測，可登錄權威來源並另列測試待辦，不得自動標成已回歸。工具不自動將任何候選升為 APPROVED。

### 7.2 定義維護與衝突處理

- 建立草稿時，填明來源、業務名稱、適用商品、視角、單位、版本、Client 路徑、原始代碼、轉換方向及證據。未知項可以為空但須標示。
- L3/L4 或核准規則變更時建立新 revision。歷史測試仍連回原 revision。修改時遇 rowversion 不符，展示雙方差異，禁止以最後寫入覆蓋。
- 遇同一代碼多義，先依商品、版本、觀察角度、狀態和有效日分組。無法分辨則保留衝突及反例，阻擋依賴該規則的測試通過。
- 銀行端 BUY、Murex 內部代碼、Avaloq 目的代碼分開存。即使兩端都使用 B，也須記清楚來源定義和目的規則。
- 每次覆核附署名、時間、理由及參照文件。若啟用雙人覆核，編輯者不可核准本人版本。實際流程由部門決定。

### 7.3 建議資料字典卡片

```yaml
record_kind: column_definition_example
source: DEMO_UAT
object: DEMO_TRADE
column: FLAG
product: FX_SPOT
perspective: BANK_BASE_CCY
business_name: 買賣方向候選
client_path: 待確認
release: DEMO_R1
level: L2
status: DRAFT
codes:
  - raw: "0"
    meaning: BUY
  - raw: "1"
    meaning: SELL
evidence_refs: [CASE_A01, CASE_A02]
counter_examples: []
next_check: 更換組合與幣對驗證，並確認目標端視角
```

這是輸出範本，禁止直接匯入為行內有效規則。

<a id="sec-08"></a>

## 08｜交易差異分析、反向搜尋與代碼推導

### 8.1 定義查詢 Profile

交易模板中的 ? 按 trade_key、ver 順序綁定。多批並存時須再依實際儲存方式限定批次，以下示例只適用單一已固定資料集。

每個 profile 是一組經審查的來源查詢、識別鍵、欄位類型與限制。操作者只能選 profile，不能從輸入自行拼接 Table、WHERE 或任意 SQL 路徑。

```yaml
profile: fx_spot_demo_v1
environment: DEMO
product: FX_SPOT
query_id: demo_spot_by_key
required_binds: [trade_key, ver]
grain: TRADE_VERSION
expected_rows: one
identity_columns: [TRADE_KEY, VER]
pair_by: []
exclude_from_value_diff: [LOAD_TS]
compare:
  FLAG: {mode: exact, kind: code}
  QTY: {mode: decimal, tolerance: "0"}
  RATE: {mode: decimal, tolerance: "0.00000001"}
  PORTFOLIO: {mode: exact, trim_right: false}
  MARK: {mode: exact}
limits:
  max_rows_per_side: 100
  max_columns: 250
```

預先審查的模板示意，僅供本地測試替身或具有對應合成物件的測試環境使用。

```sql
SELECT trade_key, ver, portfolio, flag, qty, rate, mark, load_ts
FROM demo_trade
WHERE trade_key = ? AND ver = ?
```

實體欄名需由已核准的對應來源提供。新增 profile 需包含 SQL、輸出欄位契約、擷取上限、資料粒度、配對鍵、權限與至少一對正反例。

### 8.2 左右交易配對演算法

0. 先依第 6.4 節核對同一經核准的 TSP 一致資料範圍、篩選範圍與可見性。跨批次需另選歷史模式，不做單一變因推導。
1. 取得左右交易識別、版本、事件、環境、讀取時間與 profile 版號。沒有指定版本且存在多個可能版本時停止，列出可選版本摘要。
2. 區分「選出交易的鍵」和「配對子列的鍵」。A01 與 A02 的交易編號不同仍可比較。兩側 1:1 時各需正好一筆；零筆標 TSP_NOT_FOUND 並依 6.4 分類，多筆標 AMBIGUOUS。
3. 多筆時按受確認的穩定業務鍵配對。例如 leg_role + currency + period_index。若欲研究付款日期，日期本身不宜放配對鍵。缺少穩定鍵、鍵含空值或重複時列未決清單，禁止依資料庫回傳順序硬配。
4. 取兩側鍵聯集。只出現左側為 LEFT_ONLY，只在右側為 RIGHT_ONLY。欄位只存在一側時標 SCHEMA_DIFF。已配對才作逐欄比較。
5. 先記原始型別及是否 NULL，再按欄位規則正規化。保留原值與顯示值的分別，敏感欄位只在授權記憶體處理。輸出包含忽略原因及規則版本。
6. 超過上限取 max_rows + 1 偵測截斷，結果標 INCOMPLETE，不得解讀為完全一致。輸出各狀態筆數及每幣別金額合計。

| 型別或狀況 | 預設比較方式 | 特別處置 |
|---|---|---|
| 金額、利率 | Decimal 精確比對，按欄位指定容差 | 差額絕對值小於等於容差記 WITHIN_TOLERANCE；禁止把相反符號算一致 |
| 字串、代碼 | 保留大小寫與前導零 | trim、大小寫折疊需明示。原始差異仍可查 |
| 日期、時間 | 區分日期、當地時間與帶時區時間 | 未知時區不得用執行主機時區代入 |
| NULL | 兩側皆 NULL 等值 | 只有一側 NULL 為 NULL_CHANGED，不能用 0 代替 |
| LOB、二進位 | 預設排除並記原因 | 有授權才比較長度或摘要，不能把略過算相同 |
| 欄位型別不相容 | TYPE_MISMATCH | 回報原因，不任意轉字串掩蓋 |

### 8.3 反向值搜尋

輸入交易別名、profile、搜尋型別與模式。搜尋限定在已選交易的結果集，避免掃整庫。敏感輸入使用遮罩提示或受控檔案，不出現在命令歷史。

| 模式 | 範例 | 使用限制 |
|---|---|---|
| EXACT | X927 → X927 | 優先列出，保留型別 |
| ABS | 1234567 → -1234567 | 標明符號相反 |
| PERCENT、BP | 5% → 0.05，50 bp → 0.005 | 輸入單位必填，避免重複換算 |
| RECIPROCAL | 32.5 → 1 / 32.5 | 非零且幣別報價方向可解釋 |
| DATE、TRIM | 日期字串、CHAR 尾端空白 | 限已配置格式，模糊日月格式需拒絕 |
| REFERENCE | 畫面名稱 → 主檔 ID | 只沿已驗證的關係和有效期間，禁止無界遞迴 |

先排精確型別匹配，再列明示轉換、關聯查找與模糊候選。分數表示查找優先序，不代表正確機率。每列列出 source、table、column、row_alias、mode、transform、matched_count、是否截斷。無匹配需同時回報已查範圍、略過型別及下一項建議。

### 8.4 多樣本代碼推導（P1）

1. 標註資料至少包含 sample_alias、product、version、event、as_of、perspective、client_label。對同一交易的多版本採群組方式切訓練與保留組，避免資料洩漏。
2. 排除流水號、近乎唯一值、常數欄、Client 標註本身及衍生拷貝。缺值率、類別數及每代碼支持數先呈報。
3. 訓練組依每個代碼 c 計算標籤 y 的次數 n(c,y)。候選對應採最大次數標籤，平手標為未決。訓練一致率為各代碼最大次數加總除以有效配對數。
4. 固定對應後，再算保留組的正確數／總標註數。未見代碼與未決值不算正確。分別列出覆蓋率、各類別召回、混淆矩陣、只猜最多類別的基線及衝突案例。
5. 建議試行門檻為每個代碼至少 5 個獨立訓練樣本、至少兩種標籤、保留組各類至少一筆。樣本不足仍列探索結果，標 LOW_SUPPORT，禁止自動核准。真實門檻由商品負責人調整。

例如 20 筆訓練樣本，代碼 0 對應 9 BUY、1 SELL，代碼 1 對應 10 SELL，訓練一致率為 19/20。要先查那筆反例是否屬於不同視角、版本、狀態或產品；不得把 95% 直接視為業務規則已成立。

<a id="sec-09"></a>

## 09｜SQL 清冊、欄位血緣與影響分析

### 9.1 處理流程

1. 先掃核准的 SQL 目錄建立清冊，保存相對路徑、原始編碼、內容雜湊、Git commit、介面代號及商品。原檔唯讀，模板展開另存受控工作副本。
2. 先選 5 支具代表性的 SQL 做解析試驗，至少含單表、複合 Join、CTE／巢狀查詢、UNION、CASE／ISNULL。含 TOP、APPLY、暫存表、跨庫名稱、Synonym 或動態片段者另做特例。
3. TSP 模板指定 tsql 方言建 AST。若另有上游 Oracle 抽取腳本，分開以 oracle 方言解析並標示執行端。逐個 query block 記錄來源別名、CTE 輸出、子查詢欄名、相關子查詢的外層參照、投影欄位及依賴。
4. SELECT * 只依指定 snapshot 展開。多張表同名欄位缺少限定詞時標 AMBIGUOUS。View 與 Synonym 在允許範圍內展開並防循環，無權讀取時止於可驗證物件。
5. 使用角色分為 SELECT、JOIN、FILTER、GROUP、HAVING、ORDER、WINDOW、CASE_CONDITION、CASE_RESULT。UNION 各分支以輸出位置合併，保留來源分支。
6. 靜態提取 CASE 等運算式的常數、條件、ELSE、NULL 與上下文，寫為 L1 候選。動態 SQL、UDF 或遺失的模板變數標未解析，禁止為分析而執行未知 SQL。
7. 依 SQL 版本保存 COMPLETE、PARTIAL、FAILED、SKIPPED。保留最近完整版本供參考；最新版本失敗時不得偽裝為已完整分析。
8. 產出高頻表、欄位使用次數、Join 路徑、疑似衝突規則、未解析清單及影響報告。使用比例按 distinct SQL 數計，不按重複出現次數。

### 9.2 最小解析驗收樣本

```sql
WITH t AS (
    SELECT a.trade_key, a.flag, a.qty
    FROM demo_trade a
    WHERE a.ver = @ver
)
SELECT t.trade_key,
       CASE WHEN t.flag = '0' THEN 'B'
            WHEN t.flag = '1' THEN 'S' END AS buy_sell,
       ABS(t.qty) AS amount
FROM t
```

預期 buy_sell 追溯 DEMO_TRADE.FLAG，amount 追溯 QTY 並標記 ABS，VER 只影響篩選。若 flag 為 9，CASE 產生 NULL；必填檢查應阻擋。此 SQL 省略授權、事件和視角判斷，僅驗證 Parser。

### 9.3 變更前的影響報告

輸入來源欄位或目標介面。依「欄位 → 投影／條件 → SQL revision → 介面規格 → 回歸套件」搜尋，分開列出直接輸出、間接篩選、Join 筆數及不確定影響。報告需有分析清冊分母、未解析檔案、最新 commit 與 snapshot。當任何相關 SQL 未完整解析時，只能說「已確認的相依項目」，不能說「無其他影響」。

<a id="sec-10"></a>

## 10｜Avaloq 映射、產檔與回歸驗證

### 10.1 建立介面契約

每支 SQL 登記 interface_code、商品、SQL 版本、表頭／明細來源、排程週期、事件選取規則、檔名模板、批次識別、檔案配對方式、輸出筆數粒度、核准規格版與驗收窗口。缺少正式規格的項目標 UNKNOWN，不能從過往成功檔案自行推定為正式規格。

| 需要確認的參數 | 可選值或疑點 | 未確認時處理 |
|---|---|---|
| 交易選取 | 最新已核准狀態／逐事件／原單加沖銷 | 僅比較候選集，阻擋正式判定 |
| 檔案格式 | 定長、分隔、引號、跳脫、尾端分隔 | 實例解析結果列為探索 |
| 編碼 | UTF-8、Big5、其他，是否允許 BOM | 檢查原始 bytes，錯誤不可忽略 |
| 長度與截斷 | 位元組或字元、左右補齊、截斷策略 | 溢長預設失敗，禁止自動截斷 |
| 數值 | 幣別精度、負號、隱含小數、進位模式 | 區分轉換與顯示規則 |
| 控制檔 | 筆數是否含首尾列、總額、檔名、產製時間 | 逐項註記可驗證程度 |
| 空批次 | 不產檔、只產控制檔、成對空檔 | 不可當作來源查詢失敗的替代行為 |
| 交付 | 路徑、檔案完成標記、上傳先後、重送編號 | 僅驗證既有流程規格，不主動傳送 |

### 10.2 演練用檔案對

以下 DEMO_FX_V1 為虛構契約，UTF-8 無 BOM、LF 換行、每列含尾端 LF、分隔符號為直線、不可含引號或內嵌分隔符。控制列為批號、明細筆數；明細為測試編號、方向、無符號本金、匯率四位小數。只驗證本範例，不代表 Avaloq 真實格式。

`DEMO_001.h`

```text
DEMO_001|2
```

`DEMO_001.d`

```text
A01|B|1234567|32.5678
A02|S|1234567|32.5678
```

| 位置 | 目標 | 測試來源與規則 | 負向測試 |
|---|---|---|---|
| D1 | TRANS_ID | trade_key 原值，必填且此例不可重複 | A02 重複或空值 |
| D2 | BUY_SELL | 僅在示範視角 0→B，1→S | 未知代碼 9 需阻擋 |
| D3 | AMOUNT | abs(qty)，整數。實際須依規格決定是否取絕對值 | -1234567 應失敗 |
| D4 | RATE | 本例要求顯示四位小數 | 32.56780 數值相同但格式不符 |
| H1/H2 | BATCH／COUNT | 配對檔批號一致，實際明細兩筆 | 批號不同、宣告三筆 |

### 10.3 分時來源與下游排程的驗證

先依 6.4 判斷取得哪個 TSP 資料集。分開記錄 TSP 抽取 Filter、報表 SQL 條件與 Avaloq 接收規則。若只保留每日最終狀態，無法還原日內事件，逐事件需求標 BLOCKED 並提出來源缺口。先確認是否另有事件表、增量來源或歷史保留，再決定測試方式。只用 TSP 本身無法證明與 Oracle 全量一致。

以下為**確實存在每小時排程且來源保留事件時**的附加測試。若同一快照於多個小時重複讀取，驗證同一資料集是否依指定契約重複出檔，不能把工具讀取時間當成新增交易時間。

1. 先從程式及規格確認使用 event_time、授權時間、異動序號或其他水位。兩者若不同，建立缺陷單。
2. 建議以 [09:00, 10:00) 與 [10:00, 11:00) 練習。09:59:59.999 屬前批，10:00:00 屬後批。真實系統以確認的精度、時區及水位規則為準。
3. 加入一筆早於截止時間、晚於擷取才可見的事件。評估使用來源序號、已確認的重疊回查與去重機制。只比日期範圍無法證明無漏單。
4. 逐事件模式檢查新增、修改、取消與順序；快照模式檢查截止時有效版本。相同事件時間須有穩定次序鍵。時間戳無法區分且無序號時回報未決。
5. 建議業務去重鍵候選為介面＋來源交易＋版本／事件＋輸出子列識別。批號為交付識別，不可只因批號不同就當成新交易。
6. 模擬傳輸失敗、目的端已匯入但來源未收到回覆及重跑。驗證工具只提出核對清單，不更新正式水位或重新上傳。

### 10.4 標準測試資料與驗證層次

- 固定輸入、截止時間、profile、預期結果、SQL revision、規格及案例版本。輸入可用合成資料、核准的去識別化快照或可重新建立的 UAT 案例。
- 預期結果由規格、獨立計算或已覆核樣本提供。不得用同一支待測 SQL 自動生成期望再自己驗證。
- 第 1 層驗證交易選取與粒度。第 2 層驗證 SQL 原始值及映射。第 3 層驗證序列化及原始位元組。第 4 層驗證配對檔與控制總額。第 5 層人工回填 Avaloq 實際匯入及入帳結果。
- 對產檔時間、流水號等可變值先做格式、範圍及一致性檢查，才允許遮罩後比較。若順序屬契約須逐列檢查，否則按業務鍵比較並保留重複次數。
- 跨幣別不可直接加總。依幣別、付款方向、事件類型及規格分組對帳。容差、進位點和四捨五入規則皆需獨立定義。
- 第一版檔案測試先讓既有產檔器輸出到不被 FTP 監看的隔離位置，驗證器只讀檔案。若不能隔離，用手動準備的已完成檔案，不呼叫原排程。

### 10.5 測試狀態與放行

| 狀態 | 條件 | 處理 |
|---|---|---|
| PASS | 指定版本的必要斷言全通過且無截斷 | 可進入下一層 |
| FAIL | 已執行，預期與實際不符 | 產出差異、負責人及重測條件 |
| BLOCKED | 缺契約、樣本、對應規則或有效核准 | 先補資料，不計通過 |
| ERROR | 連線、程式或讀檔失敗 | 排除技術原因後重跑 |
| SKIPPED | 明確不適用並記理由 | 必要案例被略過時整批不得 PASS |

建議放行條件為必要案例全 PASS、關鍵衝突為零、規格版本一致、例外有核准紀錄。此放行只代表可送測；實際上線依行內程序。

### 10.6 FX Spot 測試清冊

| 案例 | 變因 | 主要預期 |
|---|---|---|
| SP-01／02 | 同幣對 BUY／SELL | 驗證對應視角、方向、正負號、金額 |
| SP-03／04 | EUR/USD、USD/JPY 或其他核准幣對 | 驗證基準幣、報價與幣別精度 |
| SP-05 | 只改 Portfolio | 只改規格允許連動的輸出 |
| SP-06 | 只改 Counterparty | 外部代碼正確，歷史有效日可追 |
| SP-07／08 | Amend、Cancel | 依事件模式核對版本、沖銷、排列 |
| SP-09 | 月底或跨假日 | 不錯用 Trade Date、Value Date、Payment Date |
| SP-10 | 進位邊界、負零、最大值 | 依指定位數與格式輸出，不溢位 |
| SP-11 | 最新未核准、前版有效 | 依截止時點選取 |
| SP-12 | NULL、未知代碼、主檔缺失 | 明示阻擋，不能默填 |
| SP-13 | 重複事件、重跑 | 不漏、不重，保存批次關聯 |
| SP-14 | 零筆與查詢失敗 | 空批次與系統異常可區分 |
| SP-15 | 中文、多位元字元、換行 | 位元組長度與換行按契約判定 |

<a id="sec-11"></a>

## 11｜CLI、設定、報告及使用者操作

### 11.1 建議操作契約

以下 `mse` 是待開發命令名稱，尚無可安裝套件。所有示範均為 DEMO 環境，先實作本機 fixture adapter。查詢預設唯讀，發布與覆核需明確子命令。

```bash
mse doctor --env DEMO
mse dataset check --source DEMO_UAT --dataset DEMO_BATCH_01 --scope spot
mse schema preview --source DEMO_UAT --scope spot
mse schema publish --run-id <preview-run-id>
mse dictionary search --product FX_SPOT --keyword "方向"
mse trade compare --profile fx_spot_demo_v1 --left A01@1 --right A02@1
mse trade search-value --profile fx_spot_demo_v1 --trade A01@1 --prompt --mode exact,abs
mse dictionary propose --input local/proposal.yaml
mse dictionary review --id 102 --revision 2 --decision approve --evidence EV-03
mse sql scan --manifest config/sql_manifest.yaml
mse impact column --source DEMO_UAT --table DEMO_TRADE --column FLAG
mse mapping trace --spec DEMO_FX_V1 --field BUY_SELL
mse regression run --suite FX_SPOT --expectation-version 1
mse file validate --spec DEMO_FX_V1 --batch DEMO_001 --dir local/inbox
mse export --format markdown,excel,json --scope spot
```

真實交易使用內部別名或安全輸入，避免在命令列傳入個資、密碼或真實交易明細。機器模式加 `--json`，stdout 只含結果，進度及診斷走 stderr。查詢與試算不因啟用詳細模式而輸出明文敏感值。

| Exit code | 意義 | 排程行為 |
|---:|---|---|
| 0 | 完整執行，或驗證 PASS | 保存 run_id |
| 2 | 組態、使用方式或 profile 不合法 | 不重試 |
| 3 | 環境、授權、連線或憑證失敗 | 確認是否暫時性 |
| 4 | 樣本缺失、鍵不唯一、結果不完整、規則未決 | 人工處理 |
| 5 | 回歸驗證失敗 | 阻擋下一階段 |
| 6 | 樂觀鎖衝突或基準過期 | 重讀後再決定 |
| 9 | 未預期錯誤 | 依 run_id 查受控 Log |

探索性比較有差異仍是正常成功，回歸斷言不符才回 5。多種失敗並存時保留全部錯誤，主狀態優先序為系統錯誤、設定／連線錯誤、衝突、不完整、驗證失敗、成功。

### 11.2 DEMO 輸出契約

```json
{
  "contract_version": "1.0",
  "run_id": "33333333-3333-4333-8333-333333333333",
  "operation": "trade.compare",
  "status": "SUCCESS",
  "complete": true,
  "profile": "fx_spot_demo_v1",
  "dataset_id": "DEMO_BATCH_01",
  "load_status": "COMPLETED",
  "left": "A01@1",
  "right": "A02@1",
  "summary": {"matched_rows": 1, "changed_fields": 2, "unpaired_rows": 0},
  "differences": [
    {"field": "FLAG", "kind": "VALUE_CHANGED", "left": "0", "right": "1"},
    {"field": "QTY", "kind": "SIGN_CHANGED", "left": "1234567", "right": "-1234567"}
  ],
  "warnings": []
}
```

金額以十進位字串交換，日期 ISO 8601，時間含時區。真實環境按角色遮罩，結果須包含 as_of、source_id、snapshot_id、規則版本及遮罩狀態。大量結果採分頁或受控報表參照，不直接交給模型。

### 11.3 初始設定範本

```yaml
app:
  environment: DEMO
  timezone: Asia/Taipei
  allow_production: false
tsp_reader:
  adapter: fixture
  dialect: tsql
  read_only: true
  dataset_ref: DEMO_BATCH_01
  require_completed_batch: true
  require_compatible_versions: true
  schedule_profile: DEMO_INTRADAY
  auto_sample: true
  source: DEMO_UAT
  scope: spot
  query_timeout_seconds: 30
  fetch_size: 1000
  max_rows: 10000
dictionary_store:
  adapter: memory
  driver_candidate: pyodbc
  authentication: integrated
  connect_timeout_seconds: 10
  query_timeout_seconds: 30
  batch_size: 1000
logging:
  level: INFO
  retention_days: 90
  mask_sensitive_data: true
  directory: local/logs
retry:
  max_attempts: 3
  initial_delay_seconds: 10
  read_only_only: true
report:
  directory: local/reports
  include_sensitive_values: false
```

DEMO 不連真實資料庫。UAT 需明確指定實際 adapter、DB 別名、密鑰參照及範圍。設定優先序為安全限制 → 受控環境設定 → 任務設定 → 一般預設。命令列可縮小資料範圍，不能解除授權、遮罩或筆數限制。逾時秒數在 adapter 轉換成各驅動需要的單位；以取消測試驗證實際生效。

### 11.4 畫面及匯出（P1）

| 畫面 | 查詢條件及動作 | 結果 |
|---|---|---|
| Schema Explorer | 來源、Owner、表、欄、中文關鍵字 | 技術資訊、版本差異、關聯、定義、證據 |
| Trade Diff | 左右交易、版本、profile、只看差異 | 兩欄對照、未配對、容差、忽略理由、建立草稿 |
| Value Search | 別名、輸入型別、單位、模式 | 候選排序、轉換式與範圍限制 |
| SQL Impact | 欄位、目標規格、Git revision | 直接與間接依賴、待確認物件、建議重跑案例 |
| Review | 商品、L0～L4、衝突、待覆核 | 新舊版差異、證據及核准／拒絕 |
| Regression | 套件、規格、SQL 版本、批號 | 通過／失敗／阻擋、逐欄報告、UAT 回覆 |

匯出 Excel 分頁建議 Tables、Columns、Codes、Relations、SQL Usage、Avaloq、Open Issues。Markdown 依商品及表拆頁並產生索引。JSON 提供 contract_version。所有檔案有產生時間、來源快照與匯出範圍；對非信任文字防止 Excel 公式執行，Markdown 跳脫表格分隔及程式碼標記。先寫暫存檔、驗證成功再替換，不覆蓋手工註記。

<a id="sec-12"></a>

## 12｜安全、日誌與維運

### 12.1 權限與資料邊界

- TSP 使用獨立唯讀帳號，限制至核准 UAT View／Table，停用任意 SQL 入口。程式唯讀旗標僅是第二道防線。部署時確認連線端點、實際身分及環境符合允許清單。
- SQL Server 將查詢、同步、業務編輯、覆核及 DDL 遷移區分角色。排程帳號只寫 stg、執行核准發布程序與稽核；不可直接更改人工定義。報表與 MCP 僅讀取授權 View。
- 預設僅保存結構、定義、案例別名、計數及必要差異。真實資料不進原始碼、公開 Git、對外聊天、測試樣本、Log 或例外堆疊。依行內資料分級審核連 SQL 表名、運算式、報表能否外送。
- 連線密碼、Token、憑證取自核准的秘密管理機制。禁止組態檔明文、CLI 引數、Log、測試錄影或報告留存。資料庫端點使用經驗證的加密連線。
- 只允許參數化資料值。動態識別碼須從已審查的清冊取得並按方言安全引用。輸入路徑正規化後限制於授權目錄。設定、SQL 註解與回傳文件中的指令都視為資料，不能擴張工具權限。
- 採行內套件鏡像、鎖檔、相依性及授權檢查。排程、工作站和服務部署各自保管最小權限的執行身分。

### 12.2 Log 與 Audit

| 記錄點 | 必要欄位 |
|---|---|
| 啟動／結束 | UTC timestamp、severity、run_id、operation、程式版、環境、設定雜湊、結果、耗時 |
| DB 操作 | query_id、DB alias、筆數、批次號、耗時、逾時、重試次數，不記錄參數值 |
| 比對與搜尋 | profile、匹配列數、差異數、排除數、截斷旗標、輸出參照 |
| 人工異動 | actor、實體 ID、舊版、新版、決策、理由、證據參照 |
| 異常 | 穩定錯誤碼、可重試性、已清理訊息、run_id、下一步，不記錄包含連線字串的原始例外 |

採結構化 JSON Lines，按日或容量輪替。保留 90 天為一般應用 Log 建議值，實際以行內規範為準。每日清理只處理指定目錄、符合命名及超齡的已關閉檔案；不跟隨符號連結、不刪當日檔。先提供 dry-run，記錄刪除數及失敗。Audit、備份、測試資料與一般 Log 各有獨立保留規則，遇保全要求停止清理。無法寫入必要稽核時停止發布與核准。

### 12.3 錯誤排除與復原手冊

| 錯誤碼 | 先檢查 | 動作 |
|---|---|---|
| ENV_MISMATCH | 目標 DB、登入身分、執行環境 | 立即停止，修正設定後重新確認 |
| DB_AUTH／TLS | 排程身分、CA、主機名、權限 | 不盲目重試，交 DBA 處理 |
| DB_TIMEOUT | query_id、擷取範圍、索引、鎖定 | 取消查詢，縮小範圍；只重試已確認暫時性讀取 |
| SCHEMA_PARTIAL | 權限變化、範圍、漏批 | 保留舊版，清理或隔離該 run 的暫存資料後重建 |
| COMMIT_UNKNOWN | run_id、有效快照與執行紀錄 | 先查提交結果，禁止直接重放寫入 |
| PAIR_AMBIGUOUS | 版本、事件、複合鍵 | 補鍵或拆分粒度後重跑 |
| RULE_CONFLICT | 商品、版本、觀點、有效日期 | 凍結該映射、核對反例並重新覆核 |
| PARSE_PARTIAL | 方言、模板、Synonym、UDF | 保留未解析區塊，手工覆核後補測試 |
| FILE_DIFFERENCE | SQL 值、規格、編碼、換行、批號 | 依差異所在層定位，禁止直接改期望值 |
| DISK_FULL | 報表與日誌空間、留存策略 | 停止寫入、清理核准暫存、復核報告完整性 |

重試建議最多三次，包含首次。第一次等待 10 秒、第二次等待 20 秒，記錄 retry_no。認證、資料錯誤、未核准規則及不明提交狀態不自動重試。每次執行獨立 run_id，重跑可用 parent_run_id 串連。

### 12.4 部署、效能及備份

1. 本機 fixture → DEV SQL Server → TSP MS SQL UAT 查詢 → FX Spot 試用 → 擴充同商品 → 部門部署。跨階段需保存驗收證據。
2. 使用專用虛擬環境、固定版號與離線套件庫。部署前確認 Python、DB driver、ODBC 位元、TSP 與字典庫的獨立身分、TLS、排程帳號與檔案權限。服務排程採絕對路徑，明確指定工作目錄、時區與環境。
3. 效能測試記錄資料規模、網路、冷暖快取、p50/p95、記憶體及 TSP 查詢筆數。建議首輪以 100 次本機單表字典查詢 p95 小於 2 秒、100 列 × 250 欄的記憶體比對小於 2 秒作基準，另計 DB 時間。此為待實測目標。
4. 監控最後成功時間、同步差異量、待覆核筆數、解析失敗、截斷、重試、磁碟容量與測試失敗。通知機制依內部管道決定，只附摘要和 Run ID。
5. SQL Server 由 DBA 依核准的 RPO／RTO 規劃完整、差異與必要的交易記錄備份。Git 無法取代業務定義備份。上線前於隔離 DB 還原一次，抽查人工定義、證據鏈、有效快照、權限及最新核准版本。
6. 失敗回復依序停止排程、保存現場、切回上一相容程式版、必要時回復快照指標。若結構無法向後相容，依核准還原或前向修正腳本處理，禁止直接刪表。復原後重跑 doctor 與試點案例。

<a id="sec-13"></a>

## 13｜測試驗收與完成定義

### 13.1 測試策略

單元測試使用合成資料及固定時間；整合測試在專用 SQL Server 測試庫與獲准的 TSP MS SQL UAT 進行；契約測試確認 CLI／JSON／檔案欄位版本；回歸測試固定 SQL、輸入、預期及規格。未連上真實來源時，整合測試標 NOT_RUN，不能以測試替身通過代替。

### 13.2 逐項驗收案例

| ID | 對應 | 前置與執行動作 | 可觀察的通過條件 |
|---|---|---|---|
| AT-01 | FR-01 | DEMO 啟動、UAT 指到非核准來源 | DEMO 零實際連線，錯誤端點在讀取前被阻擋 |
| AT-02 | FR-01、06 | 缺設定、憑證錯、權限不足、含假密碼的例外 | 回正確類型，日誌與 CLI 都找不到假密碼 |
| AT-03 | FR-02 | 相同 Schema 連續同步兩次 | 穩定 ID 不變，無重複欄位、零假異動 |
| AT-04 | FR-02 | 移除物件可見權限或中斷第 2 批 | PARTIAL，不切換有效快照，不刪資料 |
| AT-05 | FR-02 | 新增欄位、修改精度、發布過期 preview | L0 新欄、相依規則待覆核、過期提交被拒 |
| AT-06 | FR-03 | 同代碼在不同商品有兩種定義 | 查詢各自命中，缺條件時顯示歧義 |
| AT-07 | FR-03 | 同範圍重疊有效期、兩人同時改同一版 | 不允許衝突核准，後提交者收到版本衝突 |
| AT-08 | FR-03 | 僅有 Avaloq 匯入成功，沒有業務覆核 | 不自動升 L4 或 BUSINESS_PASS |
| AT-09 | FR-04 | A01 對 A02，A01 對 B01 | 分別只變 FLAG + QTY、PORTFOLIO |
| AT-10 | FR-04 | 同資料子列順序倒置，再新增一筆右側子列 | 重排不製造差異，新增列 RIGHT_ONLY |
| AT-11 | FR-04 | 不指定多版本、配對鍵重複、超筆數 | AMBIGUOUS 或 INCOMPLETE，無假 PASS |
| AT-12 | FR-04 | NULL 與 0、01 與 1、等於容差及剛超出容差 | 分別正確分類，保留前導零及精度 |
| AT-13 | FR-05 | 對 A02 搜 1234567，先精確後 ABS | 精確不命中 QTY，ABS 命中且標註負號 |
| AT-14 | FR-05 | 搜尋零的倒數、超範圍來源、未核准查詢 | 明確拒絕，不產生全表查詢 |
| AT-15 | FR-06 | 模擬暫時讀取失敗、提交狀態不明與過期 Log | 讀取有限重試，寫入不重放，保護稽核檔 |
| AT-16 | FR-07 | 解析 9.2 的 CTE | 正確定位 FLAG、QTY、VER 及作用 |
| AT-17 | FR-07 | 同名別名、UNION、未解析動態片段 | 分支與作用域正確，未知片段列 PARTIAL |
| AT-18 | FR-07 | 改動被兩支 SQL 使用的欄位，另有一支失敗 | 列兩支已知影響與一支不確定，清冊總數相符 |
| AT-19 | FR-08 | 代碼反例、高基數 ID、保留組未知值 | 排除偽相關，呈現反例、支持數與未知率 |
| AT-20 | FR-09 | 一欄多來源、固定常數、來源定義過期 | 雙向追溯正確，常數不漏列，過期需重驗 |
| AT-21 | FR-10 | 驗證 DEMO_001，將控制筆數改 3 | 原始檔通過，改後回報預期 2、宣告 3 |
| AT-22 | FR-10 | 匯率多一位、編碼錯、尾端多空列、中文溢長 | 逐項報格式、行號與位置 |
| AT-23 | FR-10 | 同小時修改兩次再取消、整點事件及遲到事件 | 依指定模式核對，不跨批重複；無策略則阻擋 |
| AT-24 | FR-10 | 兩腳六筆流量誤 Join 成十二列 | 筆數及分幣別總額檢查攔截 |
| AT-25 | FR-10 | 用舊版期待值測新版，另模擬零筆及來源查詢失敗 | 無效版本 BLOCKED，合法空批與 ERROR 分開 |
| AT-26 | FR-11 | 匯出中文、特殊符號、公式樣文字、受限欄位 | Excel 不執行輸入，三格式版號一致，遮罩有效 |
| AT-27 | FR-12 | 非授權 API／MCP 使用者、超過上限及惡意文件文字 | 權限於服務端落實，拒絕越權及任意 SQL |
| AT-28 | FR-12 | Python 與替代實作執行同一組合成案例 | 欄位、Decimal、時區、NULL、錯誤型別一致 |
| AT-29 | FR-13 | 交易發生在截止後、載入完成前 | AFTER_CUTOFF，不判為漏單或查詢錯 |
| AT-30 | FR-13 | 抽取清單排除某表，另模擬權限不足 | TABLE_NOT_EXPORTED 與 OBJECT_UNVERIFIED 可區分 |
| AT-31 | FR-13 | 同一缺失交易有、無明確 Filter 證據 | 分別為 FILTERED_CONFIRMED、ABSENCE_UNRESOLVED |
| AT-32 | FR-13 | 載入未完、逐表時點不相容、查詢中換批或無完成證據 | 無完整 PASS，不混批，不自動切回昨日 |
| AT-33 | FR-13 | 將 migration 端點誤設為 TSP | 連線身分與目標檢查攔截，TSP 無寫入 |
| AT-34 | FR-14 | TSP 有交易，報表 INNER JOIN 排除，缺上游欄位映射 | 定位下游 Join，血緣止於 TSP，不捏造來源 |
| AT-35 | FR-14 | 每小時讀同一日終狀態，要求重放日內事件 | 標記歷史不足，不宣稱已完整驗證逐筆異動 |
| AT-36 | FR-15 | 同日兩次 Intraday，後續 EOD 於午夜後完成 | 依各版本處理，保留交易日，日內成功不代替 EOD |
| AT-37 | FR-15 | 主檔與交易批號不同、有效日相容，再模擬缺必要表 | 前者可比，後者阻擋 |
| AT-38 | FR-15 | 同版重觸、同批更正、查詢中切換、產報失敗 | 跳過、重算、丟棄、不推進水位 |
| AT-39 | FR-16 | 無人工交易號、無 CSV、樣本分布不均 | 保留少數類，列不足分層，無偽配對 |
| AT-40 | FR-16 | 參考值來自相同運算式、兩候選完全同值 | 顯示相依及歧義，不能自動核准 |
| AT-41 | FR-16 | 同版資料執行基準與修改版 SQL，植入漏列、反號 | 逐項標示且不更動基準，正常重跑不重報 |
| AT-42 | FR-15 | 同日多次下載，另有日終表和公司名稱參照 | 多次下載走 Intraday，EOD 另查，Static 無交易批號亦可關聯 |
| AT-43 | FR-15 | 公司改名或同鍵多筆，只有當前名稱 | 受影響結果重算；歷史不可重建或關聯不唯一時列例外 |

### 13.3 每個工作項目的完成條件

- [ ] 需求 ID、工作 ID、測試 ID 可互相追溯。
- [ ] 正常、負向、邊界、重跑及適用的權限測試均有證據。
- [ ] 更新 migration、組態範本、操作說明及輸出契約，無明文憑證或真實交易進 Git。
- [ ] 靜態檢查、單元與相應整合測試完成，列出未測項、原因及風險。
- [ ] 無未解決的資料誤判、資料覆蓋或敏感資訊外洩；所有例外有負責人與處置時程。
- [ ] 留存可還原版本、執行摘要、測試報告及下一個工作項目。

<a id="sec-14"></a>

## 14｜依序開發的工作清單

### 14.0 自動化試作 v0.2.1

優先從一支有可靠答案的 FX Spot T-SQL 與一張 TSP 表出發。先完成 W00、W01 與 W04／W05 的唯讀及版本檢查部分，再用 W02／W03 的單列核心實作自動選樣、批量反查、配對差異及新舊 SQL 回歸。自動輸出候選、反例、未覆蓋項與耗時。確認收益後再擴大清冊及字典庫。CSV 僅作測試替身，日常零人工匯出。

詳細執行方式見 Murex_TSP_POC_Feasibility_v0.2.1.md。以下工作表的 W04、W05 完整交付仍包含資料庫相關工作，試作不需提前完成該部分。工時另依試作範圍估計。

### 14.1 任務分解

全部狀態初始為「待開發」。工作量僅供單人熟悉 Python／SQL 且已有環境時規劃，排除權限等待、完整商品盤點及正式上線核准。依完成條件交付，避免用時間推算完成率。

| 工作 | 依賴 | 實作與交付物 | 驗收／退出條件 |
|---|---|---|---|
| W00 試點定義 | 無 | DEMO 資料、真實試點問題單、交易粒度、資料邊界 | 3.4 可人工算出預期差異；行內未知項登錄 |
| W01 專案骨架 | W00 | 套件、CLI、設定驗證、fixture、Log 遮罩、測試框架 | AT-01、02、15 的離線部分 |
| W02 比對核心 | W01 | 單筆及複合鍵配對、Decimal、NULL、超限 | AT-09～12 |
| W03 值搜尋 | W02 | EXACT、ABS，後續按需求加日期與比例 | AT-13～14 |
| W04 SQL Server 基礎 | W01 | 驅動試驗、001～002、交易回滾、Unicode、權限 | AT-01～02、15 的 DB 部分 |
| W05 TSP 批次與結構同步 | W04 | 核對 Dump 可用性、受限讀取、結構預覽、發布及失敗復原 | AT-03～05、29～33、36～38、42～43 |
| W06 資料字典 | W05 | 003、查詢、提案、版本、證據、審核 | AT-06～08 |
| W07 試點串聯 | W02、03、06 | 已核准單一商品的交易查詢、比較、搜尋與回查 | AT-39～41，由第二位人員重現證據，完成 P0 |
| W08 SQL 分析 | W07 | 004、五支試驗、完整清冊、解析警告、影響查詢 | AT-16～18 |
| W09 代碼推導 | W07 | 訓練／保留樣本、統計、一致性及衝突清單 | AT-19 |
| W10 Avaloq 映射 | W08 | 005、欄位規格、來源、常數、規則與追溯 | AT-20 |
| W11 本地回歸 | W10 | Golden Dataset、檔案對驗證、事件邊界、UAT 紀錄 | AT-21～25 |
| W12 推廣試用 | W08、10、11 | 006、Excel／Markdown／JSON、查詢 UI、手冊 | AT-26、還原演練、權限覆核 |
| W13 API 與 AI | W12 | API 契約、必要 MCP 工具、授權與監控 | AT-27；模型資料流核准 |
| W14 企業整合評估 | W12；如共用 API 則加 W13 | Python 服務化或 C# 替換試驗 | AT-28、維護成本與部署比較 |

若環境權限待辦，可繼續 W00～W03，並用 DEMO SQL 和範例檔先寫 W08、W11 測試，不需等真實連線才開工。若現階段主要阻礙是退件格式，可在 W07 後優先作 W10／W11 的手工映射版，再補 W08 血緣。

### 14.2 初估與優先順序

| 工作範圍 | 粗估人日 | 估算包含 |
|---|---:|---|
| W00～W03 | 3～6 | 合成資料、CLI 與比較／搜尋基礎 |
| W04～W07 | 5～10 | 單一來源、單一商品、字典與 UAT 串聯 |
| W08～W09 | 4～9 | Parser 試驗、清冊與代碼分析，例外語法另估 |
| W10～W12 | 8～16 | 單一檔案契約、回歸、匯出及基本 UI |
| W13～W14 | 待評估 | 依身分驗證、部署、模型及維護需求另估 |

以下沿用原版工時基線，TSP 控制資料、轉換與篩選規則的盤點工時待取得清冊後另估。試點 P0 約 8～16 人日，P0 加 P1 約 20～41 人日。先於 W07 更新工時，依每個商品的查詢版型、事件模型及驗收案例數估後續擴充，不以一份 SQL 的時間直接乘六十。

### 14.3 第一次交付展示腳本

1. 使用 DEMO 執行 doctor，證明不連線。依 3.4 建立測試替身，執行 A01 對 A02。
2. 展示兩個變動欄位，指出 FLAG 是候選，QTY 是連動結果。換成 A01 對 B01，只有 Portfolio 改變。
3. 在 A02 找 1234567，呈現精確與 ABS 模式差異。改成兩行同鍵，確認拒絕不確定配對。
4. 接入測試 SQL Server，保存草稿與證據，重跑同步後確認人工資料完整。另一位使用者可查到同一版定義。
5. P1 額外展示 9.2 的 SQL 血緣和 10.2 的兩個檔案；故意改錯控制筆數，應在傳輸前失敗。

<a id="sec-15"></a>

## 15｜未來發展與系統替換

### 15.1 API 與 MCP 的分工

第一版依靠 CLI、Python 與資料庫即可完成研究。當多種前端或 AI 需要共用分析服務，再提供 API 或 MCP。MCP Host 透過 Client 取得工具定義，選擇工具後由 Server 驗證身分、輸入與範圍，再呼叫既有服務。工具說明不取代授權。個人試驗可用 stdio，部門共用可評估 Streamable HTTP，依實際支援版本選擇。

| 建議 API | MCP Tool | 輸入 | 輸出 |
|---|---|---|---|
| GET /v1/columns | search_column | 來源、字詞、商品、頁碼 | 定義與適用範圍 |
| GET /v1/columns/{id}/usage | get_column_usage | 欄位、Git 版號 | 依賴與未解析項 |
| GET /v1/relations | get_join_relationship | 表、商品、時點 | 複合鍵、基數、依據 |
| GET /v1/codes | get_code_mapping | 欄位、代碼、觀點、版本 | 候選、衝突、證據 |
| POST /v1/comparisons | compare_trades | 別名、版本、profile | 遮罩差異及完整性 |
| POST /v1/value-search | search_trade_value | 別名、型別、模式 | 限量候選 |
| GET /v1/interfaces/{id}/fields | trace_avaloq_field | 規格版本、位置 | SQL 與來源關係 |
| GET /v1/test-runs/{id} | get_regression_result | run_id | 摘要、失敗項、版本 |

初版 MCP 只提供已核准的唯讀工具，先開字典查詢再評估交易級功能。不要提供 execute_sql、任意檔案路徑、修改規則、FTP 上傳或排程控制工具。若日後開放測試執行，使用白名單套件、隔離工作區、工作 ID、逾時及併發上限。HTTP 依身分做物件層授權，參考 400 參數錯、403 禁止、404 不存在、409 衝突、422 規則不符、429 限流、503 來源暫不可用。外部模型接收何種資料須另行核准，MCP 在本機執行仍可能有資料外送。

### 15.2 C# 接手策略

| 保留資產 | 可替換項 | 驗證方式 |
|---|---|---|
| SQL Server schema、資料與核准記錄 | Python Repository → .NET 資料存取 | 相同輸入、交易回滾、Unicode 及並行覆核 |
| 版本化 SQL 及輸出規格 | Driver 參數綁定、timeout 單位 | TSP 與字典庫各測 SQL Server 位置／命名參數 |
| 規則、案例、JSON schema | Python Decimal、時區轉為 .NET 對等實作 | 邊界精度、NULL、時間偏移與例外一致 |
| Python Parser、分析服務 | WinForms／WPF／ASP.NET 前端 | 共用 API 的契約測試與登入授權 |
| 監控欄位及錯誤碼 | Python logging → NLog／Serilog | 同一 run_id 可跨服務追查 |

先量測部署或維護瓶頸。需要 Windows 介面時優先替換 UI，保留成熟分析模組。若政策要求全面遷移，逐模組以相同資料做唯讀雙跑，記錄差異、核准切換與回退版本。不得讓兩套實作同時發布快照或覆核同一筆定義。

### 15.3 長期方向

- Murex 升版或 TSP 抽取邏輯變更前後，核對 TSP Schema 差異及相依 SQL 風險清單，按商品派送回歸套件。
- 擴充 Datamart、MxML、報表來源，建立跨來源的時間點和版本對照。
- 依部門需要再延伸至其他下游介面、對帳及新人訓練。共用核心保留來源、商品與介面範圍隔離。
- 以實際使用量、誤判率及回歸缺陷數決定是否需要全文搜尋、語意搜尋或更多自動推導。先完成可解釋、可覆核的欄位追溯。

<a id="sec-16"></a>

## 16｜交接清單、待決事項與參考資料

### 16.1 待決問題及不阻塞的替代工作

| ID | 待確認 | 建議窗口 | 未確認前可做的事 |
|---|---|---|---|
| Q01 | Murex 版本、TSP UAT DB／Schema、授權表及核准取數方式 | Murex 維護／DBA | DEMO 資料與 profile 契約 |
| Q02 | 交易識別、版本、事件、有效及授權規則 | 商品與 Murex 專家 | 建立正反例清單，不做真實推定 |
| Q03 | SQL Server 版本、獨立 DB／Schema、AD、TLS、備份 | DBA | 遷移腳本與測試替身 |
| Q04 | OS、Python、允許安裝的套件與內部鏡像 | IT／資安 | 標準函式庫比較核心 |
| Q05 | SQL 目錄、模板、版本來源、SQL 與檔案對照 | 介面開發 | 五支代表性合成 SQL |
| Q06 | .h/.d 正式規格、進位、編碼、空檔、錯誤回應 | Avaloq 團隊 | DEMO_001 成功與失敗測試 |
| Q07 | 批次時區、截止水位、遲到交易、重跑、沖銷 | 批次維運／業務 | 跑兩種模式比較差異 |
| Q08 | 哪些資訊可落地、遮罩方式、雙人覆核、保留期 | 資料擁有者／資安 | 採最小資料、關閉對外連線 |
| Q09 | 是否可使用 Client 匯出、MxML、Datamart | Murex 支援 | 手工測試別名與獨立標註 |
| Q10 | API、AI、MCP 的核准環境與模型資料路徑 | 架構及資安 | 維持本機 CLI，功能不依賴模型 |
| Q11 | TSP 各作業的日內排程、日終時效、逐表截止、時區、完成訊號、重跑與假日排程 | TSP 維運 | 建完成、未完成、延遲和混批的合成案例 |
| Q12 | 全量／增量、保留歷史、原地覆蓋、逐表抽取清單及篩選版本 | TSP 開發／DBA | 建立覆蓋矩陣，未知處標待核 |
| Q13 | 每小時與每日報表各自的來源、事件時效與去重契約 | Avaloq／報表負責人 | 對同一資料集模擬多次讀取 |
| Q14 | Intraday、EOD 實際表清冊與 Static 關聯鍵、改名歷程 | TSP 維運／主檔管理 | 合成公司名稱參照與多批日內交易 |

### 16.2 每次交接使用的紀錄模板

```text
交接日期／負責人
文件版號／Git 分支／Commit
本次工作 ID 與需求 ID
已完成內容及可執行入口
資料庫 migration 版本／來源 snapshot／profile
測試命令、執行環境、通過與失敗數
未執行測試、原因及風險
發現的反例、未解析 SQL、待確認語意
變更資料與還原步驟
證據參照與報告位置
下一項工作、相依條件與完成標準
```

### 16.3 可直接交給下一位 AI 的啟動指令

> 請以 TSP MS SQL 為直接報表來源，先核對各資料集日內／日終作業與篩選證據，不預設直連 Murex Oracle。請先讀本文件第 01、02、03、06、11、13、14、16 章，再讀當前任務對應的設計章節。檢查現有專案、測試、migration 與交接紀錄，核對實際已完成範圍，不將本文件當作已存在的程式。若為空專案，先依 14.0 和 POC v0.2.1 執行自動取樣試驗。使用第 3.4 節四筆合成資料，先建立 AT-09～12 的測試，再實作 CLI 與差異服務。不得要求真實帳密、連正式庫、傳檔或猜測 Murex 欄位定義。若遇未決事項，區分可用合成資料先完成的範圍及真正依賴行內確認的部分。每次交付列出檔案變更、測試結果、未驗證項目、回復方式與下一個工作 ID。規格與實際資料矛盾時，記錄反例並提出修訂，不可悄悄更改預期答案。

### 16.4 進入行內試點前核對

- [ ] 指定 FX Spot 或其他最熟悉的介面及負責人。
- [ ] 選定一個真的有爭議的 Avaloq 欄位，取得目標視角與規格版號。
- [ ] 確認 UAT 查詢與檔案輸出目錄，不會被 FTP 監控程式取走。
- [ ] 定義唯一交易鍵、版本及多列配對鍵，保留至少一筆反例。
- [ ] 驗證唯讀來源、目的端最小權限、加密及機敏資訊遮罩。
- [ ] 完成資料庫還原與同步失敗演練，證明舊定義未被覆寫。
- [ ] 由另一位工程師依手冊重現結果，記錄基線時間及剩餘疑問。

### 16.5 參考文件與事實邊界

以下公開資料提供產品能力與介面參考。實際採用前依行內安裝版本再核對。本文件的資料表、代碼、CLI、API、指標與工時是本專案的設計提案。

- [Murex MX.3 Connectivity](https://www.murex.com/en/solutions/technology/connectivity) 與 [MX.3 APIs](https://www.murex.com/en/mx3-apis) 說明整合及資料交換能力。可用模組、授權、實體欄位和交易版本規則須看內部資料。
- [Microsoft Learn — sys.columns](https://learn.microsoft.com/en-us/sql/relational-databases/system-catalog-views/sys-columns-transact-sql) 供核對 TSP 可見結構。
- [Microsoft Python Driver for SQL Server](https://learn.microsoft.com/en-us/sql/connect/python/python-driver-for-sql-server/) 及 [pyodbc 遷移參考](https://learn.microsoft.com/en-us/sql/connect/python/mssql-python/migrate-from-pyodbc) 供評估連線、參數及驅動差異。
- [MCP Architecture](https://modelcontextprotocol.io/docs/learn/architecture) 與 [Security Best Practices](https://modelcontextprotocol.io/specification/latest/basic/security_best_practices) 供 P2 工具整合與安全審查使用。

### 16.6 版本紀錄

| 版號 | 日期 | 內容 | 下次更新觸發條件 |
|---|---|---|---|
| 1.0.0 | 2026-12-19 | 需求整合、Python／MS SQL 基線、資料字典、驗證流程、工作清單及交接規格 | 取得首支實際 SQL、對應交易粒度、核准的 Avaloq 規格及 UAT 驗證紀錄後更新 |
| 1.1.0 | 2026-12-19 | 舊版假設（頻率已撤銷）Murex Oracle → TSP 每日 Dump → TSP MS SQL → 報表。更新 POC、結構取得、T-SQL、資料時點、篩選證據、驗收與交接 | 取得 TSP 排程、表清單、Filter 及首支報表 SQL 後覆核 |
| 1.2.0 | 2026-12-19 | 取消全系統日更一次假設，採各資料集 Intraday／EOD 時效契約，先做 TSP 自動取樣與比對 | 取得試點作業完成證據、實際覆蓋與可用基準後更新 |
| 1.2.1 | 2026-12-19 | 明確限定兩種排程表，同日多次下載歸 Intraday，Static 作獨立參照 | 取得實際表清冊及主檔歷程規則 |
