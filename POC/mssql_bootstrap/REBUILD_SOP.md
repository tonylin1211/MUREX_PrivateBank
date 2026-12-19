# Murex Schema Explorer POC 環境重建 SOP

適用版本為 POC v0.2.1。操作端使用 Linux、Bash、Python 3.12。SQL Server 可以在另一台主機。本文以全新目錄執行，指令中的相對路徑都以**目前選擇的工作目錄**為準。

## 1. 先選安裝範圍

| 手上有什麼 | 要完成什麼 | 依序執行 |
|---|---|---|
| 只有已啟用 TCP 的 SQL Server 和獨立安裝包 | 建立工具庫與字典庫 | 2、3、5、6、7、9 |
| 已有 SQL Server 和完整 POC | 建庫並驗證 FX Spot | 2、3、5、6、7、8、9 |
| 連 SQL Server 都沒有，有完整 POC | 在本機新建開發測試環境 | 2 至 9 全部 |

**完成重建會得到空的業務資料表及四筆預設詞彙。** 若要恢復舊的欄位對應、歷史資料或報告，先請 DBA 確認資料庫備份及檔案還原計畫。安裝程式沒有還原歷史資料的功能。分析程式仍以檔案保存結果，示範使用工作階段暫存表。兩個永久庫與示範須分別驗收。

## 2. 安裝前準備

1. 向交付人取得同一版安裝檔。完整包至少包含 mse、profiles、scripts/mssql、tests、mssql_bootstrap 和 pyproject.toml。獨立包需有 bootstrap.py、config.toml、requirements.txt、tools.sql、dictionary.sql、terms.sql。不要搬移原機的 .venv、帳密檔、var 或快取。
2. 向 DBA 取得目標主機、TCP 連接埠、兩個專用庫名與 SQL 登入方式。確認管理端可連線。新建庫需有建立資料庫權限，能從 master 連線並在目標庫建 schema、建表、建立外鍵、查詢中繼資料及讀寫詞彙。既有庫應由 DBA 先確認用途、權限和備份。切勿指向正式 TSP 庫。
3. 完整驗證另需可登入 tempdb 並建立工作階段暫存表的測試帳號。示範不需要建永久庫的權限。下列流程分開提示輸入兩種帳號。
4. 準備可寫的全新工作目錄及核准的 Python 套件來源。離線環境請先取得符合管理端 Python 和平台的 pymssql wheel。操作端需要 Python，SQL Server 主機不必安裝 Python。
5. 每段指令逐段執行。遇到錯誤請停止，依第 10 節排查後再繼續。請在同一個 Bash 視窗操作，重開視窗須重做第 3 節。

## 3. 定位工作目錄

先用 cd 進入解壓後的 POC 根目錄，若只拿到獨立包，直接進入含 bootstrap.py 的目錄。執行下列指令，自動辨識路徑。

```bash
pwd
umask 077
BOOT=.
if [[ -f mssql_bootstrap/bootstrap.py ]]; then BOOT=mssql_bootstrap; fi
ls "$BOOT"/{bootstrap.py,config.toml,requirements.txt,tools.sql,dictionary.sql,terms.sql}
python3.12 --version
```

應列出六個檔案及 Python 3.12.x。若找不到檔案，檢查是否多了一層解壓目錄。若找不到 Python，請依管理端作業系統的套件管理流程安裝 Python 3.12。完整包另執行下列檢查。

```bash
ls pyproject.toml mse/source/demo.sql scripts/mssql/{verify.sh,install.sh,settings.conf}
ls profiles/fx_spot_demo/config.toml tests/test_{bootstrap,workflow}.py
```

## 4. 選用步驟，僅限尚無 SQL Server 的本機開發機

已有 SQL Server 請直接前往第 5 節。此步驟使用完整包的 Linux x86_64 安裝腳本，適用於具備本機 Docker 的環境。自動安裝 Docker 的分支會使用 sudo、apt-get 和 systemctl，須先取得主機管理授權。若公司限制容器或外網下載，請由 DBA 提供可用的 SQL Server。

```bash
uname -m
cat scripts/mssql/settings.conf
bash scripts/mssql/install.sh --check
```

--check 只檢查架構與目前使用者能否使用 Docker。若未裝 Docker，先確認允許安裝 docker.io，或請管理員安裝並啟動。確認本機 Docker 可用，檢查預設容器名 murex-sql2022、資料卷 murex-sql2022-data 和主機埠 1433 是否已占用。若有同名物件，先確認是否應沿用，勿刪除。

```bash
docker ps -a --format '{{.Names}} {{.Status}} {{.Ports}}'
docker volume ls
ss -ltn
```

確認 settings.conf 的 IMAGE、EDITION、PORT、NAME、VOLUME。預設為 SQL Server 2022 Developer 開發測試環境，只綁定本機 127.0.0.1。操作端也要在同一主機。若更改 PORT，第 5 節兩份設定也要同步。

```bash
bash scripts/mssql/install.sh
```

依提示閱讀授權條款，只有同意且有權接受時才輸入 YES。輸入映像檔預設的系統管理員登入名稱，再輸入符合環境要求的新密碼，存入核准的密碼管理工具。看到「SQL Server 查詢成功」才繼續。預設最多等待 180 秒。逾時仍會保留容器及資料卷，請勿反覆執行建立腳本。

## 5. 設定目標並建立 Python 環境

用文字編輯器開啟第 3 節列出的 config.toml。設定值請保留 TOML 格式，字串加雙引號，數字不加。遠端主機請將 127.0.0.1 改成 DBA 提供的主機名稱或 IP。

| 安裝設定 | 預設值 | 操作說明 |
|---|---|---|
| host、port | 127.0.0.1、1433 | SQL Server 實際 TCP 端點 |
| tools_database | MSE_Tools | 儲存分析紀錄的專用庫 |
| dictionary_database | MSE_Dictionary | 儲存欄位字典的專用庫 |
| timeout_seconds | 30 | 登入及查詢逾時秒數 |
| log_directory | var/logs | 相對於 bootstrap.py 所在目錄，亦可用絕對路徑 |
| log_retention_days | 90 | 正整數，啟動時清理過期安裝日誌 |

兩庫名稱須不同，只能用英文字母、數字或底線，首字不能為數字，上限 128 字元，不得用系統庫名。**完整包另開 profiles/fx_spot_demo/config.toml，同步 host 和 port，保留 database="tempdb" 及 driver="pymssql"。** 兩份設定互不連動。請勿將帳密填入設定檔。

以下安裝方式擇一即可。先確認工作目錄沒有要保留的 .venv。使用 uv 的方式已在本機新目錄驗證。

```bash
uv --version
uv venv --python python3.12 .venv
uv pip install --python .venv/bin/python -r "$BOOT/requirements.txt"
```

若未安裝 uv，且系統提供 venv 及 ensurepip，使用下列方式。

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r "$BOOT/requirements.txt"
```

若採離線 pip，將最後一行換成以下指令，先將套件放入工作目錄的 wheels 子目錄。

```bash
.venv/bin/python -m pip install --no-index --find-links ./wheels -r "$BOOT/requirements.txt"
```

確認驅動可載入，再測試 TCP。此步驟尚未驗證登入。

```bash
.venv/bin/python -c 'import pymssql; print(pymssql.__version__)'
.venv/bin/python - "$BOOT/config.toml" <<'PY'
import socket, sys, tomllib
with open(sys.argv[1], "rb") as f:
    c = tomllib.load(f)
print(c["host"], c["port"], c["tools_database"], c["dictionary_database"])
with socket.create_connection((c["host"], c["port"]), c["timeout_seconds"]):
    print("TCP OK")
PY
```

核對輸出的端點與兩個庫名。看到 TCP OK 且目標正確才繼續。

## 6. 安裝永久物件

以下區塊可整段貼入互動式 Bash。密碼輸入不回顯，離開小括號後本段設定的帳密不會留在父 Shell。若由部署平台執行，直接注入 MSE_USER、MSE_PASSWORD 並執行兩行 Python 命令即可。不要啟用命令追蹤或將密碼寫入檔案。

```bash
(
  set -e
  read -rp '部署用 SQL 登入名稱 ' MSE_USER
  read -rsp '部署用 SQL 密碼 ' MSE_PASSWORD
  printf '\n'
  export MSE_USER MSE_PASSWORD
  .venv/bin/python "$BOOT/bootstrap.py"
  .venv/bin/python "$BOOT/bootstrap.py" --check
)
echo "安裝與檢查結束碼 $?"
```

預期結束碼為 0。首次安裝會先建立工具庫，再建立字典庫，兩庫各有一個 mse schema。第二次執行只補缺少的物件及預設詞彙。單獨驗收時只執行上面區塊中帶 --check 的 Python 命令，保留登入及輸出步驟。--check 不寫入資料庫，庫不存在時會失敗。

## 7. 驗收永久資料庫

確認檢查日誌中兩庫均顯示「完成」，且下列八張表都出現「已檢查」。

| 預設資料庫 | mse schema 下的資料表 | 全新安裝的預期資料 |
|---|---|---|
| MSE_Tools | AnalysisRun、FeedVersion、RegressionFinding、DiscoveryCandidate | 均為空表 |
| MSE_Dictionary | SourceObject、SourceColumn、BusinessTerm、FieldMapping | 僅 BusinessTerm 有四筆預設詞彙 |

若使用 SSMS，可重新整理「資料庫」，開新查詢視窗執行以下唯讀 SQL。自訂庫名請先替換方括號內的名稱。獨立部署不必額外安裝 SSMS。

```sql
USE [MSE_Tools];
SELECT DB_NAME() AS db_name, name AS table_name
FROM sys.tables WHERE schema_id = SCHEMA_ID('mse') ORDER BY name;
GO
USE [MSE_Dictionary];
SELECT DB_NAME() AS db_name, name AS table_name
FROM sys.tables WHERE schema_id = SCHEMA_ID('mse') ORDER BY name;
SELECT term_code, display_name FROM mse.BusinessTerm ORDER BY term_code;
GO
```

應包含 AMOUNT（金額）、BUY_SELL（買賣方向）、DATE（日期）、RATE（匯率）。既有庫可有額外資料，請勿為了符合全新環境筆數而清空。--check 檢查必要表、欄名、基本型別、字串長度、可空性及詞彙，未全面比對約束及數值精度。

## 8. 完整包限定，驗證 FX Spot 示範

在 POC 根目錄執行。先清除可能殘留的部署用環境變數，依提示改用測試帳號。

```bash
(
  unset MSE_USER MSE_PASSWORD
  bash scripts/mssql/verify.sh
)
echo "POC 驗證結束碼 $?"
```

確認下列結果同時成立。

- 顯示 SQL Server 版本和「合成交易 160」。暫存表 #feeds 與 #trades 在工作階段結束後釋放，無須在永久庫尋找。
- 本版完整測試輸出 Ran 30 tests 及 OK，沒有失敗或略過的測試。
- 三筆報告輸出依序如下。首次執行應為 COMPLETED，已有相同且有效的報告時可能為 SKIPPED。

| 作業 | 預期 result | 判讀 |
|---|---|---|
| 日內回歸 | DIFFERENCES | 樣本含預設差異 |
| 日內 BUY_SELL 探索 | CANDIDATES_ONLY | 候選供人工判讀 |
| 日終回歸 | DIFFERENCES | 使用設定檔中的 demo_date |

結束碼應為 0。依各筆 report 路徑開啟 report.json 及同目錄的 report.html。預設位於 var/mssql 下。報告屬合成資料抽樣結果，不能作為真實 Murex 欄位驗收證據。

## 9. 留存紀錄與交接

將下表複製到安裝工單。不要附上密碼、完整環境變數或未遮蔽的連線資訊。

| 項目 | 填寫內容 |
|---|---|
| 作業資訊 | 日期、操作人、環境代號、交付版本、獨立包或完整包 |
| 軟體版本 | Python、pymssql、SQL Server 版本 |
| 永久物件 | 實際庫名、八張表、四筆預設詞彙、--check 結束碼 |
| 完整包驗證 | 合成交易筆數、測試結果、三份報告路徑，獨立包填不適用 |
| 交接 | 日誌位置、異常處理紀錄、複核人、備份或還原需求 |

安裝日誌位於 $BOOT/var/logs/bootstrap-日期.log，容器建立日誌位於專案 var/logs，分析日誌位於 var/mssql/logs。三者分別由安裝 config.toml、settings.conf 的 LOG_DAYS、示範 config.toml 控制保存天數。日誌清理不涵蓋分析報告。依環境政策限制檔案存取，請 DBA 收回臨時部署權限。

## 10. 故障排除與安全重跑

| 現象 | 處理方式 |
|---|---|
| 找不到 python3.12、uv 或 ensurepip | 確認 Python 版本。缺少 ensurepip 時可選 uv，或由管理員安裝該系統的 Python 3.12 venv 套件。在新的工作目錄重建，避免沿用不完整的 .venv。 |
| pymssql 匯入失敗 | 確認用 .venv/bin/python 安裝及執行，檢查套件來源、平台與 wheel 版本。 |
| TCP 失敗或逾時 | 核對兩份設定、DNS、TCP 監聽埠及防火牆。遠端主機不能使用管理端自己的 127.0.0.1。 |
| Docker 同名或逾時 | 用 docker ps -a 查看狀態。預設名稱可用 docker logs --tail 80 murex-sql2022 查錯。確認為正確且已停止的舊容器後，可用 docker start murex-sql2022 啟動，再回到第 5 節。 |
| 登入失敗或權限不足 | 核對 SQL 登入、目標實例及 master 存取權，請 DBA 分別核查建庫、建表或 tempdb 權限。保留日誌中的 SQL code。 |
| 工具庫完成，字典庫失敗 | 建庫獨立提交，每庫各自交易。修復權限或空間後重跑第 6 節。勿刪除已成功的庫。 |
| 欄位不相容 | 停止部署，交由 DBA 將現有結構與 tools.sql、dictionary.sql 比對，備份並評估遷移。程式不會自動改欄位。 |
| --check 成功但示範失敗 | 兩者使用不同設定。檢查 profiles/fx_spot_demo/config.toml、測試帳號及目前工作目錄。單獨檢查主程式時請注意 WAITING、BLOCKED 或 ERROR。 |

若安裝到錯誤實例，立即停止後續操作，保留日誌與新增物件清單，交由 DBA 確認處置。不要自行刪除資料庫、資料卷、舊報告或以重裝覆蓋既有環境。
