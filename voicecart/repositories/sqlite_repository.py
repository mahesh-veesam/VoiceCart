"""Small SQLite repository for demo conversations and commerce records."""

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator
from uuid import uuid4

from voicecart.repositories.ports import RepositoryBusy, RepositoryError


class SQLiteRepository:
    def __init__(self, database_path: Path | str):
        self.database_path = Path(database_path)
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.database_path, timeout=10)
        connection.row_factory = sqlite3.Row
        return connection

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        try:
            connection = self._connect()
            try:
                with connection:
                    yield connection
            finally:
                connection.close()
        except sqlite3.Error as error:
            code = getattr(error, "sqlite_errorcode", 0) or 0
            if code & 0xFF in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
                raise RepositoryBusy("Storage is busy.") from error
            raise RepositoryError("Storage operation failed.") from error

    def _initialize(self) -> None:
        with self._connection() as db:
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS conversations (
                    conversation_id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    language TEXT NOT NULL DEFAULT 'en',
                    pending_action TEXT,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS active_conversations (
                    user_id TEXT PRIMARY KEY,
                    conversation_id TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS chat_messages (
                    message_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    conversation_id TEXT NOT NULL,
                    user_id TEXT NOT NULL,
                    role TEXT NOT NULL CHECK(role IN ('user','assistant')),
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE INDEX IF NOT EXISTS idx_chat_messages_user_conversation
                    ON chat_messages(user_id, conversation_id);
                CREATE TABLE IF NOT EXISTS quotes (
                    quote_id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    product_id TEXT NOT NULL,
                    quantity INTEGER NOT NULL,
                    unit_price_inr INTEGER NOT NULL,
                    total_inr INTEGER NOT NULL,
                    address TEXT NOT NULL,
                    payment_method TEXT NOT NULL,
                    status TEXT NOT NULL,
                    expires_at TEXT NOT NULL,
                    idempotency_key TEXT NOT NULL UNIQUE
                );
                CREATE TABLE IF NOT EXISTS orders (
                    order_id TEXT PRIMARY KEY,
                    idempotency_key TEXT NOT NULL UNIQUE,
                    quote_id TEXT NOT NULL,
                    user_id TEXT NOT NULL,
                    product_id TEXT NOT NULL,
                    quantity INTEGER NOT NULL,
                    total_inr INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    delivery_status TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    expected_delivery_at TEXT
                );
                CREATE TABLE IF NOT EXISTS returns (
                    return_id TEXT PRIMARY KEY,
                    idempotency_key TEXT NOT NULL UNIQUE,
                    order_id TEXT NOT NULL,
                    user_id TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS feedback (
                    feedback_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id TEXT NOT NULL,
                    rating INTEGER NOT NULL CHECK(rating BETWEEN 1 AND 5),
                    comment TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS preferences (
                    user_id TEXT PRIMARY KEY,
                    delivery_updates INTEGER NOT NULL DEFAULT 0,
                    address TEXT NOT NULL DEFAULT '',
                    payment_method TEXT NOT NULL DEFAULT 'UPI'
                );
                CREATE TABLE IF NOT EXISTS repository_migrations (
                    migration_id TEXT PRIMARY KEY,
                    applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE INDEX IF NOT EXISTS idx_orders_user_created ON orders(user_id, created_at DESC);
                CREATE INDEX IF NOT EXISTS idx_orders_quote ON orders(quote_id, status);
                CREATE INDEX IF NOT EXISTS idx_returns_order ON returns(user_id, order_id);
                CREATE INDEX IF NOT EXISTS idx_feedback_user ON feedback(user_id, feedback_id DESC);
                CREATE INDEX IF NOT EXISTS idx_quotes_status_expiry ON quotes(status, expires_at);
                """
            )
            preference_columns = {row["name"] for row in db.execute("PRAGMA table_info(preferences)").fetchall()}
            if "payment_method" not in preference_columns:
                db.execute("ALTER TABLE preferences ADD COLUMN payment_method TEXT NOT NULL DEFAULT 'UPI'")
            order_columns = {row["name"] for row in db.execute("PRAGMA table_info(orders)").fetchall()}
            if "product_name" not in order_columns:
                db.execute("ALTER TABLE orders ADD COLUMN product_name TEXT NOT NULL DEFAULT ''")
            if "expected_delivery_at" not in order_columns:
                db.execute("ALTER TABLE orders ADD COLUMN expected_delivery_at TEXT")
            db.execute(
                "UPDATE orders SET expected_delivery_at=date(created_at, '+5 days') "
                "WHERE expected_delivery_at IS NULL"
            )
            db.execute("UPDATE preferences SET payment_method='UPI' WHERE payment_method='Mock UPI'")
            db.execute("UPDATE preferences SET payment_method='Cash on Delivery' WHERE payment_method='Mock Cash on Delivery'")
            order_status_migration = "orders-start-as-placed-v1"
            if not db.execute(
                "SELECT 1 FROM repository_migrations WHERE migration_id=?",
                (order_status_migration,),
            ).fetchone():
                db.execute(
                    """
                    UPDATE orders
                    SET delivery_status='order placed'
                    WHERE status='confirmed'
                      AND delivery_status='delivered'
                      AND NOT EXISTS (
                          SELECT 1 FROM returns
                          WHERE returns.order_id=orders.order_id
                      )
                    """
                )
                db.execute(
                    "INSERT INTO repository_migrations(migration_id) VALUES(?)",
                    (order_status_migration,),
                )

    def count_confirmed_orders(self) -> int:
        with self._connection() as db:
            return int(db.execute("SELECT COUNT(*) FROM orders WHERE status='confirmed'").fetchone()[0])

    def get_or_create_active_conversation(self, user_id: str) -> str:
        with self._connection() as db:
            db.execute(
                "INSERT INTO active_conversations(user_id,conversation_id) VALUES(?,?) "
                "ON CONFLICT(user_id) DO NOTHING", (user_id, str(uuid4())),
            )
            row = db.execute("SELECT conversation_id FROM active_conversations WHERE user_id=?", (user_id,)).fetchone()
            return str(row["conversation_id"])

    def save_message(self, conversation_id: str, user_id: str, role: str, content: str) -> None:
        with self._connection() as db:
            owner = db.execute(
                "INSERT INTO conversations(conversation_id,user_id) VALUES(?,?) "
                "ON CONFLICT(conversation_id) DO UPDATE SET updated_at=CURRENT_TIMESTAMP "
                "WHERE conversations.user_id=excluded.user_id",
                (conversation_id, user_id),
            )
            if owner.rowcount != 1:
                raise ValueError("Conversation belongs to a different account.")
            db.execute(
                "INSERT INTO chat_messages(conversation_id,user_id,role,content) VALUES(?,?,?,?)",
                (conversation_id, user_id, role, content),
            )

    def get_messages(self, conversation_id: str, user_id: str, limit: int = 1000) -> list[dict[str, Any]]:
        with self._connection() as db:
            rows = db.execute(
                "SELECT role,content,created_at FROM chat_messages WHERE conversation_id=? AND user_id=? ORDER BY message_id DESC LIMIT ?",
                (conversation_id, user_id, limit),
            ).fetchall()
        return [dict(row) for row in reversed(rows)]

    def latest_chat_message_id(self) -> int:
        """Return a cutoff so background clearing won't remove messages sent afterward."""
        with self._connection() as db:
            row = db.execute("SELECT COALESCE(MAX(message_id), 0) FROM chat_messages").fetchone()
        return int(row[0])

    def clear_chat_history(self, user_id: str, through_message_id: int | None = None) -> None:
        with self._connection() as db:
            # Chat history is separate from an in-progress checkout/return. Keep
            # its pending confirmation intact when the user clears messages.
            if through_message_id is None:
                db.execute("DELETE FROM chat_messages WHERE user_id=?", (user_id,))
            else:
                db.execute(
                    "DELETE FROM chat_messages WHERE user_id=? AND message_id<=?",
                    (user_id, through_message_id),
                )

    def get_conversation(self, conversation_id: str, user_id: str) -> dict[str, Any]:
        with self._connection() as db:
            row = db.execute("SELECT * FROM conversations WHERE conversation_id=? AND user_id=?", (conversation_id, user_id)).fetchone()
        return dict(row) if row else {"conversation_id": conversation_id, "user_id": user_id, "language": "en", "pending_action": None}

    def begin_turn(self, conversation_id: str, user_id: str, language: str) -> dict[str, Any] | None:
        """Set the language without writing back an earlier pending action."""
        with self._connection() as db:
            result = db.execute(
                "INSERT INTO conversations(conversation_id,user_id,language) VALUES(?,?,?) "
                "ON CONFLICT(conversation_id) DO UPDATE SET language=excluded.language,updated_at=CURRENT_TIMESTAMP "
                "WHERE conversations.user_id=excluded.user_id",
                (conversation_id, user_id, language),
            )
            if not result.rowcount:
                raise ValueError("Conversation belongs to a different account.")
            payload = db.execute(
                "SELECT pending_action FROM conversations WHERE conversation_id=? AND user_id=?",
                (conversation_id, user_id),
            ).fetchone()[0]
        return json.loads(payload) if payload else None

    def save_conversation(self, conversation_id: str, user_id: str, language: str, pending_action: dict[str, Any] | None) -> None:
        payload = json.dumps(pending_action, ensure_ascii=False) if pending_action else None
        with self._connection() as db:
            result = db.execute(
                "INSERT INTO conversations(conversation_id,user_id,language,pending_action) VALUES(?,?,?,?) "
                "ON CONFLICT(conversation_id) DO UPDATE SET language=excluded.language,pending_action=excluded.pending_action,updated_at=CURRENT_TIMESTAMP "
                "WHERE conversations.user_id=excluded.user_id",
                (conversation_id, user_id, language, payload),
            )
            if not result.rowcount:
                raise ValueError("Conversation belongs to a different account.")

    def consume_pending_action(self, conversation_id: str, user_id: str, pending_action: dict[str, Any]) -> bool:
        """Only one turn can claim the exact action this customer was shown."""
        with self._connection() as db:
            return self._consume(db, conversation_id, user_id, pending_action)

    @staticmethod
    def _consume(db: sqlite3.Connection, conversation_id: str, user_id: str, pending: dict) -> bool:
        result = db.execute(
            "UPDATE conversations SET pending_action=NULL, updated_at=CURRENT_TIMESTAMP "
            "WHERE conversation_id=? AND user_id=? AND pending_action=?",
            (conversation_id, user_id, json.dumps(pending, ensure_ascii=False)),
        )
        return result.rowcount == 1

    def offer_pending_action(self, conversation_id: str, user_id: str, language: str, action: dict) -> bool:
        """Never replace an offer made by another turn while this one was running."""
        with self._connection() as db:
            result = db.execute(
                "UPDATE conversations SET language=?, pending_action=?, updated_at=CURRENT_TIMESTAMP "
                "WHERE conversation_id=? AND user_id=? AND pending_action IS NULL",
                (language, json.dumps(action, ensure_ascii=False), conversation_id, user_id),
            )
            return result.rowcount == 1

    def finish_feedback(
        self, conversation_id: str, user_id: str, pending: dict, rating: int | None, comment: str,
    ) -> bool:
        """Consume the prompt and save a voluntary rating together, exactly once."""
        with self._connection() as db:
            if pending.get("type") != "feedback" or not self._consume(db, conversation_id, user_id, pending):
                return False
            if rating is not None:
                db.execute("INSERT INTO feedback(user_id,rating,comment) VALUES(?,?,?)", (user_id, rating, comment))
            return True

    def save_quote(self, quote: dict[str, Any], idempotency_key: str, *, stock: int) -> bool:
        """Check available stock and reserve it with the same SQLite write lock."""
        with self._connection() as db:
            db.execute("BEGIN IMMEDIATE")
            used = self._inventory_in_use(db).get(quote["product_id"], 0)
            if used + quote["quantity"] > stock:
                return False
            db.execute(
                "INSERT INTO quotes VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (quote["quote_id"], quote["user_id"], quote["product_id"], quote["quantity"], quote["unit_price_inr"], quote["total_inr"], quote["address"], quote["payment_method"], quote["status"], quote["expires_at"], idempotency_key),
            )
            return True

    def get_quote(self, quote_id: str, user_id: str) -> dict[str, Any] | None:
        with self._connection() as db:
            row = db.execute("SELECT * FROM quotes WHERE quote_id=? AND user_id=?", (quote_id, user_id)).fetchone()
        return dict(row) if row else None

    def update_quote_status(self, quote_id: str, status: str) -> None:
        with self._connection() as db:
            db.execute("UPDATE quotes SET status=? WHERE quote_id=?", (status, quote_id))

    def claim_quote(self, quote_id: str, user_id: str) -> bool:
        """Only a single caller can start authorization, even across processes."""
        with self._connection() as db:
            claimed = db.execute(
                "UPDATE quotes SET status='processing' "
                "WHERE quote_id=? AND user_id=? AND status='reserved' AND expires_at>?",
                (quote_id, user_id, datetime.now(timezone.utc).isoformat()),
            )
            return claimed.rowcount == 1

    def transition_quote(self, quote_id: str, user_id: str, expected: str, status: str) -> bool:
        with self._connection() as db:
            result = db.execute(
                "UPDATE quotes SET status=? WHERE quote_id=? AND user_id=? AND status=?",
                (status, quote_id, user_id, expected),
            )
            return result.rowcount == 1

    def finalize_payment(self, order: dict, outcome: str) -> dict:
        """Publish the order and release/commit its reservation in a single transaction."""
        status, delivery, quote_status = {
            "captured": ("confirmed", "order placed", "committed"),
            "failed": ("payment_failed", "cancelled", "recovery_required"),
            "unknown": ("payment_unknown", "payment under review", "recovery_required"),
        }[outcome]
        with self._connection() as db:
            result = db.execute(
                "UPDATE orders SET status=?, delivery_status=? WHERE order_id=? AND user_id=? "
                "AND quote_id=? AND status='payment_pending'",
                (status, delivery, order["order_id"], order["user_id"], order["quote_id"]),
            )
            released = db.execute(
                "UPDATE quotes SET status=? WHERE quote_id=? AND user_id=? AND status='processing'",
                (quote_status, order["quote_id"], order["user_id"]),
            )
            if result.rowcount != 1 or released.rowcount != 1:
                raise RepositoryError("Payment state changed during checkout.")
        return {**order, "status": status, "delivery_status": delivery}

    def inventory_in_use(self) -> dict[str, int]:
        """One inventory snapshot for the whole catalog, including live reservations."""
        with self._connection() as db:
            return self._inventory_in_use(db)

    @staticmethod
    def _inventory_in_use(db: sqlite3.Connection) -> dict[str, int]:
        rows = db.execute(
            "SELECT product_id, SUM(quantity) FROM ("
            " SELECT product_id,quantity FROM quotes WHERE (status='processing' OR (status='reserved' AND expires_at>?)) "
            " AND NOT EXISTS (SELECT 1 FROM orders WHERE orders.quote_id=quotes.quote_id AND status='confirmed')"
            " UNION ALL SELECT product_id,quantity FROM orders WHERE status IN ('confirmed','payment_unknown')"
            ") GROUP BY product_id",
            (datetime.now(timezone.utc).isoformat(),),
        ).fetchall()
        return {str(row[0]): int(row[1]) for row in rows}

    def reserved_quantity(self, product_id: str) -> int:
        now = datetime.now(timezone.utc).isoformat()
        with self._connection() as db:
            row = db.execute("SELECT COALESCE(SUM(quantity),0) AS count FROM quotes WHERE product_id=? AND status='reserved' AND expires_at>?", (product_id, now)).fetchone()
        return int(row["count"])

    def sold_quantity(self, product_id: str) -> int:
        with self._connection() as db:
            row = db.execute("SELECT COALESCE(SUM(quantity),0) AS count FROM orders WHERE product_id=? AND status='confirmed'", (product_id,)).fetchone()
        return int(row["count"])

    def create_order(self, quote: dict[str, Any], idempotency_key: str) -> dict[str, Any]:
        order_id = f"VC-{idempotency_key[:8].upper()}"
        delivery_days = max(1, int(quote.get("delivery_days", 5)))
        expected_delivery_at = quote.get("expected_delivery_at") or (
            (datetime.now(timezone.utc).date() + timedelta(days=delivery_days)).isoformat()
        )
        with self._connection() as db:
            db.execute(
                "INSERT OR IGNORE INTO orders(order_id,idempotency_key,quote_id,user_id,product_id,quantity,total_inr,status,delivery_status,product_name,expected_delivery_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (order_id, idempotency_key, quote["quote_id"], quote["user_id"], quote["product_id"], quote["quantity"], quote["total_inr"], "payment_pending", "awaiting payment", quote.get("product_name", ""), expected_delivery_at),
            )
            row = db.execute("SELECT * FROM orders WHERE idempotency_key=?", (idempotency_key,)).fetchone()
        return dict(row)

    def get_order(self, order_id: str, user_id: str) -> dict[str, Any] | None:
        with self._connection() as db:
            row = db.execute("SELECT * FROM orders WHERE order_id=? AND user_id=?", (order_id.upper(), user_id)).fetchone()
        return dict(row) if row else None

    def update_order_status(self, order_id: str, status: str, delivery_status: str) -> None:
        with self._connection() as db:
            db.execute("UPDATE orders SET status=?,delivery_status=? WHERE order_id=?", (status, delivery_status, order_id))

    def list_orders(self, user_id: str) -> list[dict[str, Any]]:
        with self._connection() as db:
            rows = db.execute("SELECT * FROM orders WHERE user_id=? ORDER BY created_at DESC, rowid DESC", (user_id,)).fetchall()
        return [dict(row) for row in rows]

    def delete_demo_order_detail(self, user_id: str, order_id: str) -> bool:
        """Delete one order and its return, quote, and pending confirmation records."""
        with self._connection() as db:
            db.execute("BEGIN IMMEDIATE")
            order = db.execute(
                "SELECT quote_id FROM orders WHERE order_id=? AND user_id=? AND status!='payment_pending'",
                (order_id, user_id),
            ).fetchone()
            if not order:
                return False
            quote_id = str(order["quote_id"])
            db.execute("DELETE FROM returns WHERE order_id=? AND user_id=?", (order_id, user_id))
            db.execute("DELETE FROM orders WHERE order_id=? AND user_id=?", (order_id, user_id))
            db.execute("DELETE FROM quotes WHERE quote_id=? AND user_id=?", (quote_id, user_id))
            pending_actions = db.execute(
                "SELECT conversation_id,pending_action FROM conversations WHERE user_id=? AND pending_action IS NOT NULL",
                (user_id,),
            ).fetchall()
            for pending in pending_actions:
                try:
                    action = json.loads(pending["pending_action"])
                except (TypeError, json.JSONDecodeError):
                    continue
                if not isinstance(action, dict):
                    continue
                is_related_order = action.get("type") in {"return", "delete", "feedback"} and action.get("order_id") == order_id
                is_related_quote = action.get("type") == "purchase" and action.get("quote_id") == quote_id
                if is_related_order or is_related_quote:
                    db.execute(
                        "UPDATE conversations SET pending_action=NULL WHERE conversation_id=? AND user_id=?",
                        (pending["conversation_id"], user_id),
                    )
        return True

    def create_return(self, order: dict[str, Any], idempotency_key: str) -> dict[str, Any] | None:
        return_id = f"VR-{order['order_id'].removeprefix('VC-').upper()}"
        with self._connection() as db:
            db.execute(
                "INSERT OR IGNORE INTO returns(return_id,idempotency_key,order_id,user_id,status) "
                "SELECT ?,?,order_id,user_id,'requested' FROM orders WHERE order_id=? AND user_id=? "
                "AND status='confirmed' AND delivery_status IN ('delivered','return window open')",
                (return_id, idempotency_key, order["order_id"], order["user_id"]),
            )
            row = db.execute(
                "SELECT * FROM returns WHERE idempotency_key=? AND user_id=? AND order_id=?",
                (idempotency_key, order["user_id"], order["order_id"]),
            ).fetchone()
        return dict(row) if row else None

    def save_feedback(self, user_id: str, rating: int, comment: str) -> None:
        with self._connection() as db:
            db.execute("INSERT INTO feedback(user_id,rating,comment) VALUES(?,?,?)", (user_id, rating, comment))

    def list_feedback(self, user_id: str, limit: int = 20) -> list[dict[str, Any]]:
        with self._connection() as db:
            rows = db.execute(
                "SELECT rating, comment FROM feedback WHERE user_id=? ORDER BY feedback_id DESC LIMIT ?",
                (user_id, limit),
            ).fetchall()
        return [dict(row) for row in rows]

    def get_preferences(self, user_id: str) -> dict[str, Any]:
        with self._connection() as db:
            row = db.execute("SELECT * FROM preferences WHERE user_id=?", (user_id,)).fetchone()
        return dict(row) if row else {"user_id": user_id, "delivery_updates": 0, "address": "", "payment_method": "UPI"}

    def save_preferences(self, user_id: str, delivery_updates: bool, address: str, payment_method: str = "UPI") -> None:
        with self._connection() as db:
            db.execute("INSERT INTO preferences(user_id,delivery_updates,address,payment_method) VALUES(?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET delivery_updates=excluded.delivery_updates,address=excluded.address,payment_method=excluded.payment_method", (user_id, int(delivery_updates), address.strip(), payment_method))

    def get_return_for_order(self, order_id: str, user_id: str) -> dict[str, Any] | None:
        with self._connection() as db:
            row = db.execute("SELECT * FROM returns WHERE order_id=? AND user_id=? ORDER BY created_at DESC LIMIT 1", (order_id, user_id)).fetchone()
        return dict(row) if row else None
