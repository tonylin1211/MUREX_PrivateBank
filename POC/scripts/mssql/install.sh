#!/usr/bin/env bash
# 僅供本機開發測試。可安裝 Docker、下載映像並建立永久資料卷，重跑前先確認既有資源。
set -Eeuo pipefail
umask 077
cd "$(dirname "$0")"
source ./settings.conf
logs=../../var/logs
mkdir -p "$logs"
find "$logs" -maxdepth 1 -type f -name 'mssql-install-*.log' -mtime "+$((LOG_DAYS-1))" -delete
log() { printf '%s %s\n' "$(date -Is)" "$*" | tee -a "$logs/mssql-install-$(date +%F).log"; }
trap 'log "安裝中斷，行號 $LINENO"' ERR
trap 'unset MSSQL_SA_PASSWORD SQLCMDPASSWORD' EXIT
log "檢查 SQL Server $EDITION 安裝環境"
if [[ $(uname -m) != x86_64 ]]; then log '需要 x86_64'; exit 1; fi
if [[ ${1:-} == --check ]]; then
    command -v docker || { log '尚未安裝 Docker'; exit 1; }
    docker info >/dev/null
    exit 0
fi
if ! command -v docker >/dev/null; then
    log '使用系統套件管理員安裝 docker.io，請確認套件清單'
    sudo apt-get update
    sudo apt-get install docker.io
fi
engine=(docker)
if ! docker info >/dev/null 2>&1; then
    sudo systemctl start docker
    engine=(sudo docker)
fi
server() { "${engine[@]}" "$@"; }
# 確認目前操作的是本機引擎，避免在遠端 Docker 主機建立資源。
case "$(server context inspect --format '{{.Endpoints.docker.Host}}')" in
    unix://*) ;;
    *) log '僅允許本機 Docker'; exit 1 ;;
esac
if [[ -n ${DOCKER_HOST:-} && $DOCKER_HOST != unix://* ]]; then log '請先切回本機 Docker'; exit 1; fi
# 同名容器或資料卷可能包含既有資料，任一存在即停止。
if server container inspect "$NAME" >/dev/null 2>&1; then
    log "已有同名容器 $NAME，未覆寫"
    exit 1
fi
if server volume inspect "$VOLUME" >/dev/null 2>&1; then
    log "已有資料卷 $VOLUME，未覆寫"
    exit 1
fi
log "下載 $IMAGE"
server pull "$IMAGE"
read -rp '僅供開發測試。已閱讀並接受 Microsoft SQL Server 授權條款？輸入 YES 繼續 ' answer
if [[ $answer != YES ]]; then log '未接受授權，停止建立容器'; exit 1; fi
read -rp '請輸入映像檔預設的 SQL Server 系統管理員帳號：' admin_user
if [[ -z $admin_user ]]; then log '未提供管理員帳號'; exit 1; fi
read -rsp '請輸入新的 SQL Server 系統管理員強密碼並妥善保存：' MSSQL_SA_PASSWORD
printf '\n'
if (( ${#MSSQL_SA_PASSWORD} < 8 )); then log '密碼過短'; exit 1; fi
export MSSQL_SA_PASSWORD
SQLCMDPASSWORD=$MSSQL_SA_PASSWORD
export SQLCMDPASSWORD
if [[ ${engine[0]} == sudo ]]; then
    engine=(sudo --preserve-env=MSSQL_SA_PASSWORD,SQLCMDPASSWORD docker)
fi
log "建立 $NAME，僅綁定 127.0.0.1:$PORT"
server run -d --name "$NAME" --restart unless-stopped \
    -p "127.0.0.1:$PORT:1433" -v "$VOLUME:/var/opt/mssql" \
    --log-driver json-file --log-opt max-size="$LOG_SIZE" --log-opt max-file="$LOG_FILES" \
    -e ACCEPT_EULA=Y -e MSSQL_PID="$EDITION" -e MSSQL_SA_PASSWORD "$IMAGE"
# 容器啟動不代表資料庫已可登入，以實際查詢成功作為就緒條件。
deadline=$((SECONDS + WAIT_SECONDS))
while (( SECONDS < deadline )); do
    if server exec -e SQLCMDPASSWORD "$NAME" /opt/mssql-tools18/bin/sqlcmd \
        -S localhost -U "$admin_user" -C -b -Q 'SELECT @@VERSION' 2>/dev/null; then
        log "SQL Server 查詢成功，連線位置 127.0.0.1,$PORT"
        exit 0
    fi
    sleep "$POLL_SECONDS"
done
log "查詢逾時，請檢查 docker logs $NAME。保留容器及資料卷。"
exit 1
