"""SQLite-хранилище. Инициализация схемы и подключение."""
import sqlite3
import uuid
from datetime import date, datetime
from pathlib import Path
from typing import Optional

from src.logging_config import get_logger

log = get_logger("storage")


def _db_path(config: dict) -> str:
    path = config.get("storage", {}).get("database_path", "data/linked_bot.db")
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    return path


def get_connection(config: dict) -> sqlite3.Connection:
    path = _db_path(config)
    return sqlite3.connect(path, check_same_thread=False)


def init_db(config: dict) -> None:
    """Создаёт таблицы, если их ещё нет. При смене схемы conversations пересоздаёт таблицу."""
    conn = get_connection(config)
    try:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS conversations (
                id TEXT PRIMARY KEY,
                link TEXT,
                status TEXT,
                created_at TEXT,
                updated_at TEXT
            );
        """)
        # Миграция: если таблица старая (нет колонки link), пересоздать
        cursor = conn.execute("PRAGMA table_info(conversations)")
        columns = [row[1] for row in cursor.fetchall()]
        if columns and "link" not in columns:
            conn.execute("CREATE TABLE conversations_new (id TEXT PRIMARY KEY, link TEXT, status TEXT, created_at TEXT, updated_at TEXT)")
            conn.execute("""
                INSERT INTO conversations_new (id, link, status, created_at, updated_at)
                SELECT id,
                    CASE WHEN id LIKE 'conversation_%' THEN NULL ELSE 'https://www.linkedin.com/messaging/thread/' || id || '/' END,
                    COALESCE(pipeline_stage, 'new'),
                    created_at,
                    updated_at
                FROM conversations
            """)
            conn.execute("DROP TABLE conversations")
            conn.execute("ALTER TABLE conversations_new RENAME TO conversations")
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS messages (
                id TEXT PRIMARY KEY,
                conversation_id TEXT,
                external_id TEXT,
                from_contact INTEGER,
                text TEXT,
                sent_at TEXT
            );
            CREATE TABLE IF NOT EXISTS processed_actions (
                id TEXT PRIMARY KEY,
                action_type TEXT,
                target_id TEXT,
                conversation_id TEXT,
                performed_at TEXT
            );
            CREATE TABLE IF NOT EXISTS pipeline_stages (
                conversation_id TEXT PRIMARY KEY,
                stage TEXT,
                updated_at TEXT
            );
            CREATE TABLE IF NOT EXISTS daily_quota (
                date TEXT PRIMARY KEY,
                connections_accepted INTEGER DEFAULT 0,
                messages_sent INTEGER DEFAULT 0,
                cycles_run INTEGER DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS connection_acceptance_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_at TEXT NOT NULL,
                count_accepted INTEGER NOT NULL DEFAULT 0
            );
        """)
        # Миграция messages: убрать колонку processed_at
        cursor = conn.execute("PRAGMA table_info(messages)")
        msg_columns = [row[1] for row in cursor.fetchall()]
        if msg_columns and "processed_at" in msg_columns:
            conn.execute("""
                CREATE TABLE messages_new (
                    id TEXT PRIMARY KEY,
                    conversation_id TEXT,
                    external_id TEXT,
                    from_contact INTEGER,
                    text TEXT,
                    sent_at TEXT
                )
            """)
            conn.execute("""
                INSERT INTO messages_new (id, conversation_id, external_id, from_contact, text, sent_at)
                SELECT id, conversation_id, external_id, from_contact, text, sent_at FROM messages
            """)
            conn.execute("DROP TABLE messages")
            conn.execute("ALTER TABLE messages_new RENAME TO messages")
        conn.commit()
    finally:
        conn.close()


def log_connection_acceptance_run(config: dict, count_accepted: int) -> None:
    """Пишет в connection_acceptance_runs один запуск и увеличивает daily_quota на сегодня."""
    if count_accepted <= 0:
        return
    log.info("log_connection_acceptance_run count_accepted=%s", count_accepted)
    conn = get_connection(config)
    try:
        run_at = datetime.now().isoformat()
        conn.execute(
            "INSERT INTO connection_acceptance_runs (run_at, count_accepted) VALUES (?, ?)",
            (run_at, count_accepted),
        )
        today = date.today().isoformat()
        conn.execute(
            """
            INSERT INTO daily_quota (date, connections_accepted, messages_sent, cycles_run)
            VALUES (?, ?, 0, 0)
            ON CONFLICT(date) DO UPDATE SET
                connections_accepted = connections_accepted + excluded.connections_accepted
            """,
            (today, count_accepted),
        )
        conn.commit()
    finally:
        conn.close()


def get_daily_connections_accepted(config: dict) -> int:
    """Возвращает число принятых connections за сегодня."""
    conn = get_connection(config)
    try:
        row = conn.execute(
            "SELECT connections_accepted FROM daily_quota WHERE date = ?",
            (date.today().isoformat(),),
        ).fetchone()
        return row[0] if row else 0
    finally:
        conn.close()


def get_connection_acceptance_stats(config: dict, limit: int = 20) -> list[tuple[str, int]]:
    """Последние запуски: список (run_at, count_accepted), от новых к старым."""
    conn = get_connection(config)
    try:
        rows = conn.execute(
            "SELECT run_at, count_accepted FROM connection_acceptance_runs ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [(r[0], r[1]) for r in rows]
    finally:
        conn.close()


def _normalize_conversation_id(raw: str) -> str:
    """Префикс conv_ для id диалога, если его ещё нет."""
    if not raw:
        return raw
    if raw.startswith("conv_") or raw.startswith("conversation_"):
        return raw
    return f"conv_{raw}"


def save_conversations_and_messages(
    config: dict,
    conversations: list[dict],
) -> tuple[int, int]:
    """
    Сохраняет диалоги и их сообщения в conversations и messages.
    conversations: список {conversation_id, link?, messages: [{text, from_contact, sent_at, external_id}]}.
    link — полный URL диалога (если нет, строится из conversation_id).
    Возвращает (количество обновлённых диалогов, количество сохранённых сообщений).
    """
    if not conversations:
        return (0, 0)
    conn = get_connection(config)
    now = datetime.now().isoformat()
    conv_count = 0
    msg_count = 0
    try:
        for c in conversations:
            raw_cid = c.get("conversation_id") or ""
            cid = _normalize_conversation_id(raw_cid)
            msgs = c.get("messages") or []
            if not cid:
                continue
            link = c.get("link")
            if link is None and raw_cid and not raw_cid.startswith("conversation_"):
                link = f"https://www.linkedin.com/messaging/thread/{raw_cid}/"
            log.info("save_conversation id=%s messages_count=%s", cid[:60], len(msgs))
            conn.execute(
                """
                INSERT INTO conversations (id, link, status, created_at, updated_at)
                VALUES (?, ?, 'new', ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    link = excluded.link,
                    updated_at = excluded.updated_at
                """,
                (cid, link, now, now),
            )
            conv_count += 1
            for m in msgs:
                ext_id = m.get("external_id") or ""
                msg_id = f"{cid}:{ext_id}" if ext_id else f"{cid}:message_{uuid.uuid4().hex}"
                from_contact = 1 if m.get("from_contact") else 0
                text = (m.get("text") or "")[:10000]
                sent_at = m.get("sent_at")
                conn.execute(
                    """
                    INSERT OR REPLACE INTO messages (id, conversation_id, external_id, from_contact, text, sent_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (msg_id, cid, ext_id, from_contact, text, sent_at),
                )
                msg_count += 1
                preview = (text or "").replace("\n", " ")[:80]
                log.info("save_message conversation_id=%s from_contact=%s text_preview=%s", cid[:40], from_contact, preview)
        conn.commit()
    finally:
        conn.close()
    log.info("save_conversations_and_messages_done conv_count=%s msg_count=%s", conv_count, msg_count)
    return (conv_count, msg_count)
