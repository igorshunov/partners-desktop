#!/usr/bin/env bash
# Одноразовый локальный кластер PostgreSQL для разработки и тестов.
#
#   scripts/dev_db.sh start    создать (при необходимости) и запустить кластер в .devdb/
#   scripts/dev_db.sh stop     остановить кластер
#   scripts/dev_db.sh reset [НОМЕР]  пересоздать базу: schema.sql, seed_reference.sql и импорт файлов
#                              задания 68810 (база partners, по умолчанию) или 59885 (база partners_59885)
#   scripts/dev_db.sh status   показать состояние кластера
#   scripts/dev_db.sh dsn      напечатать строку подключения для PARTNERS_DSN
#   scripts/dev_db.sh psql     открыть psql в базе partners
#   scripts/dev_db.sh sql ...  выполнить psql в базе partners с любыми ключами, например -f db/queries.sql
#
# Порт по умолчанию 55432, сокеты в /tmp, вход без пароля (trust), роль и база partners.
# Если порт занят чужим сервером, задайте другой: PARTNERS_DB_PORT=55433 scripts/dev_db.sh start
# Кластер лежит в каталоге .devdb/ репозитория; системные службы и Docker не используются.

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PGBIN="${PGBIN:-/opt/homebrew/bin}"
PGDATA="${PARTNERS_DB_DIR:-$ROOT/.devdb}"
PORT="${PARTNERS_DB_PORT:-55432}"
SOCKET_DIR="${PARTNERS_DB_SOCKET:-/tmp}"
DB_NAME="${PARTNERS_DB_NAME:-partners}"
DB_ROLE="partners"
DSN="postgresql://${DB_ROLE}@127.0.0.1:${PORT}/${DB_NAME}"

export PATH="$PGBIN:$PATH"

cluster_running() {
    pg_ctl -D "$PGDATA" status >/dev/null 2>&1
}

# Если кластер уже запущен, порт берётся из его postmaster.pid (4-я строка), а не из настроек.
adopt_running_port() {
    if cluster_running; then
        PORT="$(sed -n '4p' "$PGDATA/postmaster.pid")"
        DSN="postgresql://${DB_ROLE}@127.0.0.1:${PORT}/${DB_NAME}"
    fi
}

port_is_busy() {
    pg_isready -h 127.0.0.1 -p "$PORT" >/dev/null 2>&1
}

start_cluster() {
    adopt_running_port
    if [ ! -f "$PGDATA/PG_VERSION" ]; then
        echo "Создаю кластер в $PGDATA"
        initdb -D "$PGDATA" -U "$DB_ROLE" --auth=trust -E UTF8 \
            --locale-provider=icu --icu-locale=ru-RU >/dev/null
    fi
    if cluster_running; then
        echo "Кластер уже запущен (порт $PORT)"
    else
        if port_is_busy; then
            echo "Порт $PORT занят другим сервером PostgreSQL; кластер не запущен." >&2
            echo "Выберите свободный порт: PARTNERS_DB_PORT=55433 $0 start" >&2
            exit 1
        fi
        pg_ctl -D "$PGDATA" -l "$PGDATA/server.log" -w \
            -o "-p $PORT -k $SOCKET_DIR -c listen_addresses=127.0.0.1" start >/dev/null
        echo "Кластер запущен: порт $PORT, сокеты $SOCKET_DIR"
    fi
    if ! psql -h "$SOCKET_DIR" -p "$PORT" -U "$DB_ROLE" -d postgres -Atc \
        "SELECT 1 FROM pg_database WHERE datname = '$DB_NAME'" | grep -q 1; then
        createdb -h "$SOCKET_DIR" -p "$PORT" -U "$DB_ROLE" "$DB_NAME"
        echo "База $DB_NAME создана"
    fi
    echo "PARTNERS_DSN=$DSN"
}

stop_cluster() {
    if cluster_running; then
        pg_ctl -D "$PGDATA" -m fast -w stop >/dev/null
        echo "Кластер остановлен"
    else
        echo "Кластер не запущен"
    fi
}

reset_database() {
    local source_set="${1:-68810}"
    local db_name="$DB_NAME"
    if [ "$source_set" != "68810" ]; then
        db_name="${DB_NAME}_${source_set}"
    fi
    start_cluster >/dev/null
    dropdb -h "$SOCKET_DIR" -p "$PORT" -U "$DB_ROLE" --if-exists "$db_name"
    createdb -h "$SOCKET_DIR" -p "$PORT" -U "$DB_ROLE" "$db_name"
    psql -h "$SOCKET_DIR" -p "$PORT" -U "$DB_ROLE" -d "$db_name" -v ON_ERROR_STOP=1 -q \
        -f "$ROOT/db/schema.sql" -f "$ROOT/db/seed_reference.sql"
    (cd "$ROOT" && PARTNERS_DSN="postgresql://${DB_ROLE}@127.0.0.1:${PORT}/${db_name}" \
        uv run python -m app.etl --set "$source_set")
    psql -h "$SOCKET_DIR" -p "$PORT" -U "$DB_ROLE" -d "$db_name" -v ON_ERROR_STOP=1 -q \
        -f "$ROOT/db/verify_counts.sql"
}

case "${1:-}" in
    start) start_cluster ;;
    stop) stop_cluster ;;
    reset) reset_database "${2:-}" ;;
    status)
        adopt_running_port
        if cluster_running; then
            echo "Кластер запущен, порт $PORT"
        else
            echo "Кластер не запущен"
        fi
        ;;
    dsn)
        adopt_running_port
        echo "$DSN"
        ;;
    psql)
        adopt_running_port
        exec psql -h "$SOCKET_DIR" -p "$PORT" -U "$DB_ROLE" -d "$DB_NAME" ;;
    sql)
        shift
        adopt_running_port
        exec psql -h "$SOCKET_DIR" -p "$PORT" -U "$DB_ROLE" -d "$DB_NAME" -v ON_ERROR_STOP=1 "$@"
        ;;
    *)
        echo "Использование: $0 start|stop|reset [68810|59885]|status|dsn|psql|sql" >&2
        exit 2
        ;;
esac
