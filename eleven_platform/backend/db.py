"""Multi-tenant SQLite persistence for Eleven Platform (Alexa-style Backend)."""

import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import time
from contextlib import contextmanager

DB_PATH = os.environ.get(
    "ELEVEN_DB_PATH",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "eleven.db"),
)


def _hash_password(password: str, salt: str | None = None) -> str:
    if salt is None:
        salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000)
    return f"{salt}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        salt, digest = stored.split("$", 1)
    except ValueError:
        return False
    expected = _hash_password(password, salt)
    return hmac.compare_digest(expected, stored)


@contextmanager
def get_conn():
    # WAL (set once in init_db): reads never wait for a write. Load test on
    # the VPS, 8 robots at once: 683 turns/s, p99 26 ms (default mode: p99 1.7 s).
    # NORMAL sync is crash-safe in WAL; a power cut may drop the last commits.
    # ponytail: one SQLite file; move to Postgres when several server processes share it
    conn = sqlite3.connect(DB_PATH, check_same_thread=False, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA synchronous = NORMAL;")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    with get_conn() as conn:
        conn.execute("PRAGMA journal_mode = WAL;")  # stored in the file, stays on
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS memories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tenant_id TEXT NOT NULL,
                text TEXT NOT NULL,
                created_at INTEGER NOT NULL,
                FOREIGN KEY (tenant_id) REFERENCES tenants(tenant_id) ON DELETE CASCADE
            );
            CREATE INDEX IF NOT EXISTS idx_memories_tenant ON memories(tenant_id);

            -- Family circle: accounts whose robots may message each other (both must agree)
            CREATE TABLE IF NOT EXISTS circle (
                from_tenant TEXT NOT NULL,
                to_tenant TEXT NOT NULL,
                accepted INTEGER NOT NULL DEFAULT 0,
                created_at INTEGER NOT NULL,
                PRIMARY KEY (from_tenant, to_tenant),
                FOREIGN KEY (from_tenant) REFERENCES tenants(tenant_id) ON DELETE CASCADE,
                FOREIGN KEY (to_tenant) REFERENCES tenants(tenant_id) ON DELETE CASCADE
            );

            -- Voice messages waiting for a robot that was offline
            CREATE TABLE IF NOT EXISTS robot_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                to_device TEXT NOT NULL,
                from_name TEXT NOT NULL,
                text TEXT NOT NULL,
                created_at INTEGER NOT NULL,
                FOREIGN KEY (to_device) REFERENCES devices(device_id) ON DELETE CASCADE
            );
            CREATE INDEX IF NOT EXISTS idx_robot_messages_device ON robot_messages(to_device);

            CREATE TABLE IF NOT EXISTS password_resets (
                tenant_id TEXT PRIMARY KEY,
                token_hash TEXT NOT NULL,
                expires INTEGER NOT NULL,
                created_at INTEGER NOT NULL,
                FOREIGN KEY (tenant_id) REFERENCES tenants(tenant_id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS app_settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS tenants (
                tenant_id TEXT PRIMARY KEY,
                email TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                owner_name TEXT NOT NULL DEFAULT 'Ajay',
                home_city TEXT NOT NULL DEFAULT 'Delhi',
                tts_voice TEXT NOT NULL DEFAULT 'en-IN-NeerjaNeural',
                persona_prompt TEXT NOT NULL DEFAULT '',
                created_at INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS devices (
                device_id TEXT PRIMARY KEY,
                tenant_id TEXT NOT NULL,
                name TEXT NOT NULL DEFAULT 'Eleven Robot',
                device_token TEXT NOT NULL,
                fw_version TEXT NOT NULL DEFAULT '0.1.0',
                volume INTEGER NOT NULL DEFAULT 70,
                muted INTEGER NOT NULL DEFAULT 0,
                online INTEGER NOT NULL DEFAULT 0,
                rssi INTEGER NOT NULL DEFAULT 0,
                heap INTEGER NOT NULL DEFAULT 0,
                uptime INTEGER NOT NULL DEFAULT 0,
                last_seen INTEGER NOT NULL DEFAULT 0,
                FOREIGN KEY (tenant_id) REFERENCES tenants(tenant_id) ON DELETE CASCADE
            );

            -- Factory list of real robots. The factory secret is flashed into the
            -- robot; /v1/register trades it for the robot's own login token.
            CREATE TABLE IF NOT EXISTS firmware_releases (
                version TEXT PRIMARY KEY,
                sha256 TEXT NOT NULL,
                size INTEGER NOT NULL,
                created_at INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS device_inventory (
                device_id TEXT PRIMARY KEY,
                factory_secret_hash TEXT NOT NULL,
                token_hash TEXT NOT NULL DEFAULT '',
                pair_code TEXT NOT NULL DEFAULT '',
                pair_expires INTEGER NOT NULL DEFAULT 0,
                pair_fails INTEGER NOT NULL DEFAULT 0,
                lost INTEGER NOT NULL DEFAULT 0,
                created_at INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS conversations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tenant_id TEXT NOT NULL,
                device_id TEXT NOT NULL,
                user_text TEXT NOT NULL,
                reply_text TEXT NOT NULL,
                intent TEXT NOT NULL DEFAULT 'chat',
                created_at INTEGER NOT NULL,
                FOREIGN KEY (tenant_id) REFERENCES tenants(tenant_id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS alarms (
                id TEXT PRIMARY KEY,
                tenant_id TEXT NOT NULL,
                device_id TEXT NOT NULL,
                kind TEXT NOT NULL DEFAULT 'alarm', -- alarm | timer | reminder
                label TEXT NOT NULL,
                trigger_at INTEGER NOT NULL,        -- unix epoch seconds
                repeat_daily INTEGER NOT NULL DEFAULT 0,
                enabled INTEGER NOT NULL DEFAULT 1,
                fired INTEGER NOT NULL DEFAULT 0,
                FOREIGN KEY (tenant_id) REFERENCES tenants(tenant_id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS routines (
                id TEXT PRIMARY KEY,
                tenant_id TEXT NOT NULL,
                device_id TEXT NOT NULL,
                name TEXT NOT NULL,
                trigger_time TEXT NOT NULL,         -- HH:MM (24h) or 'voice'
                actions_json TEXT NOT NULL,         -- JSON list of actions
                enabled INTEGER NOT NULL DEFAULT 1,
                last_run_date TEXT NOT NULL DEFAULT '',
                FOREIGN KEY (tenant_id) REFERENCES tenants(tenant_id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS list_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tenant_id TEXT NOT NULL,
                list_name TEXT NOT NULL DEFAULT 'shopping',
                text TEXT NOT NULL,
                done INTEGER NOT NULL DEFAULT 0,
                created_at INTEGER NOT NULL,
                FOREIGN KEY (tenant_id) REFERENCES tenants(tenant_id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS mesh_nodes (
                node_id TEXT PRIMARY KEY,
                tenant_id TEXT NOT NULL,
                gateway_device_id TEXT NOT NULL,
                name TEXT NOT NULL,
                protocol TEXT NOT NULL DEFAULT 'esp_now', -- esp_now | ble_mesh | zigbee2mqtt | matter
                hops INTEGER NOT NULL DEFAULT 1,
                rssi INTEGER NOT NULL DEFAULT -65,
                battery INTEGER NOT NULL DEFAULT 100,
                online INTEGER NOT NULL DEFAULT 1,
                last_seen INTEGER NOT NULL,
                FOREIGN KEY (tenant_id) REFERENCES tenants(tenant_id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS smart_devices (
                id TEXT PRIMARY KEY,
                tenant_id TEXT NOT NULL,
                name TEXT NOT NULL,
                room TEXT NOT NULL DEFAULT 'Living Room',
                kind TEXT NOT NULL DEFAULT 'light',     -- light | fan | plug
                protocol TEXT NOT NULL DEFAULT 'zigbee2mqtt',
                state_on INTEGER NOT NULL DEFAULT 0,
                brightness INTEGER NOT NULL DEFAULT 100,
                gateway_node_id TEXT NOT NULL DEFAULT '',
                FOREIGN KEY (tenant_id) REFERENCES tenants(tenant_id) ON DELETE CASCADE
            );

            -- Every portal query filters by account; the scheduler scans due alarms
            CREATE INDEX IF NOT EXISTS idx_devices_tenant ON devices(tenant_id);
            CREATE INDEX IF NOT EXISTS idx_conv_tenant ON conversations(tenant_id, id);
            CREATE INDEX IF NOT EXISTS idx_alarms_tenant ON alarms(tenant_id);
            CREATE INDEX IF NOT EXISTS idx_alarms_due ON alarms(enabled, fired, trigger_at);
            CREATE INDEX IF NOT EXISTS idx_routines_tenant ON routines(tenant_id);
            CREATE INDEX IF NOT EXISTS idx_lists_tenant ON list_items(tenant_id);
            CREATE INDEX IF NOT EXISTS idx_mesh_tenant ON mesh_nodes(tenant_id);
            CREATE INDEX IF NOT EXISTS idx_smart_tenant ON smart_devices(tenant_id);
            """
        )
        # Columns added after a database was first created
        cols = {r["name"] for r in conn.execute("PRAGMA table_info(device_inventory)")}
        if "lost" not in cols:
            conn.execute("ALTER TABLE device_inventory ADD COLUMN lost INTEGER NOT NULL DEFAULT 0")


def create_tenant(email: str, password: str, owner_name: str = "Ajay", home_city: str = "Delhi") -> dict:
    tenant_id = "ten_" + secrets.token_hex(6)
    now = int(time.time())
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO tenants (tenant_id, email, password_hash, owner_name, home_city, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (tenant_id, email.lower().strip(), _hash_password(password), owner_name.strip() or "Ajay", home_city.strip() or "Delhi", now),
        )
        # Seed default smart home devices & routine for immediate demo/testing
        conn.execute(
            "INSERT INTO smart_devices (id, tenant_id, name, room, kind, protocol, state_on) VALUES (?, ?, ?, ?, ?, ?, ?)",
            ("dev_" + secrets.token_hex(4), tenant_id, "Bedroom Light", "Bedroom", "light", "zigbee2mqtt", 0),
        )
        conn.execute(
            "INSERT INTO smart_devices (id, tenant_id, name, room, kind, protocol, state_on) VALUES (?, ?, ?, ?, ?, ?, ?)",
            ("dev_" + secrets.token_hex(4), tenant_id, "Ceiling Fan", "Living Room", "fan", "esp_now", 0),
        )
    return get_tenant_by_id(tenant_id)


def authenticate_tenant(email: str, password: str) -> dict | None:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM tenants WHERE email = ?", (email.lower().strip(),)).fetchone()
        if not row or not verify_password(password, row["password_hash"]):
            return None
        d = dict(row)
        d.pop("password_hash", None)
        return d


def get_tenant_by_id(tenant_id: str) -> dict | None:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM tenants WHERE tenant_id = ?", (tenant_id,)).fetchone()
        if not row:
            return None
        d = dict(row)
        d.pop("password_hash", None)
        return d


def update_tenant_settings(tenant_id: str, owner_name: str, home_city: str, tts_voice: str, persona_prompt: str) -> dict | None:
    with get_conn() as conn:
        conn.execute(
            "UPDATE tenants SET owner_name = ?, home_city = ?, tts_voice = ?, persona_prompt = ? WHERE tenant_id = ?",
            (owner_name, home_city, tts_voice, persona_prompt, tenant_id),
        )
    return get_tenant_by_id(tenant_id)


TEST_TOKEN = "test-token"
# Dev-only shortcut for robots still flashed with DEVICE_TOKEN "test-token".
# Off unless ELEVEN_ALLOW_TEST_TOKEN=1; never set it on the public server.
ALLOW_TEST_TOKEN = os.environ.get("ELEVEN_ALLOW_TEST_TOKEN") == "1"


PAIR_CODE_TTL = 600   # seconds a spoken pairing code stays valid
PAIR_MAX_FAILS = 5    # wrong codes before the robot must issue a new one


def _sha(s: str) -> str:
    # Plain SHA-256 is enough: factory secrets and tokens are 32-byte random values
    return hashlib.sha256(s.encode()).hexdigest()


def add_inventory(device_id: str) -> str:
    """Factory step: record a robot and return its factory secret (shown once)."""
    secret = secrets.token_urlsafe(32)
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO device_inventory (device_id, factory_secret_hash, created_at) VALUES (?, ?, ?)",
            (device_id, _sha(secret), int(time.time())),
        )
    return secret


def register_device(device_id: str, factory_secret: str, reset: bool = False) -> str | None:
    """Trade a factory secret for a new login token. Old token stops working.
    reset=True (BOOT-button factory reset) also removes the owner and the
    owner's alarms, routines and mesh nodes on this robot, so the next owner
    starts clean."""
    token = "tok_" + secrets.token_urlsafe(32)
    with get_conn() as conn:
        inv = conn.execute("SELECT factory_secret_hash, lost FROM device_inventory WHERE device_id = ?", (device_id,)).fetchone()
        if not inv or inv["lost"] or not hmac.compare_digest(inv["factory_secret_hash"], _sha(factory_secret)):
            return None
        conn.execute("UPDATE device_inventory SET token_hash = ?, pair_code = '' WHERE device_id = ?", (_sha(token), device_id))
        if reset:
            for table, col in (("alarms", "device_id"), ("routines", "device_id"), ("mesh_nodes", "gateway_device_id"), ("devices", "device_id")):
                conn.execute(f"DELETE FROM {table} WHERE {col} = ?", (device_id,))
    return token


def new_pair_code(device_id: str) -> str:
    """Fresh 6-digit code for the robot to speak; replaces any older code."""
    code = f"{secrets.randbelow(10**6):06d}"
    with get_conn() as conn:
        conn.execute(
            "UPDATE device_inventory SET pair_code = ?, pair_expires = ?, pair_fails = 0 WHERE device_id = ?",
            (code, int(time.time()) + PAIR_CODE_TTL, device_id),
        )
    return code


def pair_device(tenant_id: str, device_id: str, name: str, pair_code: str) -> dict | None:
    """Pair a robot using the code it spoke (proves it is in the owner's hands).
    A valid code moves the robot to this account (ownership transfer); the old
    owner's alarms, routines and mesh nodes on it are removed. None = refused."""
    now = int(time.time())
    with get_conn() as conn:
        inv = conn.execute("SELECT * FROM device_inventory WHERE device_id = ?", (device_id,)).fetchone()
        if not inv or inv["lost"] or not inv["pair_code"] or now > inv["pair_expires"] or inv["pair_fails"] >= PAIR_MAX_FAILS:
            return None
        if not hmac.compare_digest(inv["pair_code"], pair_code.strip()):
            conn.execute("UPDATE device_inventory SET pair_fails = pair_fails + 1 WHERE device_id = ?", (device_id,))
            return None
        conn.execute("UPDATE device_inventory SET pair_code = '' WHERE device_id = ?", (device_id,))  # one-time
        existing = conn.execute("SELECT tenant_id FROM devices WHERE device_id = ?", (device_id,)).fetchone()
        if existing:
            if existing["tenant_id"] != tenant_id:
                for table, col in (("alarms", "device_id"), ("routines", "device_id"), ("mesh_nodes", "gateway_device_id")):
                    conn.execute(f"DELETE FROM {table} WHERE {col} = ? AND tenant_id != ?", (device_id, tenant_id))
            conn.execute("UPDATE devices SET tenant_id = ?, name = ? WHERE device_id = ?", (tenant_id, name, device_id))
        else:
            conn.execute(
                "INSERT INTO devices (device_id, tenant_id, name, device_token) VALUES (?, ?, ?, '')",
                (device_id, tenant_id, name),
            )
        return dict(conn.execute("SELECT * FROM devices WHERE device_id = ?", (device_id,)).fetchone())


RELEASES_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "releases")


def version_key(v: str) -> tuple:
    """'0.10.2' -> (0, 10, 2) so versions compare as numbers, not text."""
    try:
        return tuple(int(x) for x in v.strip().lstrip("v").split("."))
    except ValueError:
        return ()


def add_release(version: str, sha256: str, size: int) -> None:
    with get_conn() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO firmware_releases (version, sha256, size, created_at) VALUES (?, ?, ?, ?)",
            (version, sha256, size, int(time.time())),
        )


def latest_release() -> dict | None:
    with get_conn() as conn:
        rows = [dict(r) for r in conn.execute("SELECT * FROM firmware_releases")]
    rows = [r for r in rows if version_key(r["version"])]
    return max(rows, key=lambda r: version_key(r["version"]), default=None)


def set_lost(tenant_id: str, device_id: str, lost: bool) -> bool:
    """Owner marks a factory-registered robot lost (or found). A lost robot
    cannot log in, register (even after a BOOT reset) or be paired, so a
    thief cannot take it over. Ownership and data stay. False = not allowed."""
    with get_conn() as conn:
        if not conn.execute("SELECT 1 FROM devices WHERE device_id = ? AND tenant_id = ?", (device_id, tenant_id)).fetchone():
            return False
        cur = conn.execute(
            "UPDATE device_inventory SET lost = ?, pair_code = '' WHERE device_id = ?", (int(lost), device_id)
        )
        return cur.rowcount == 1


def is_lost(device_id: str) -> bool:
    with get_conn() as conn:
        row = conn.execute("SELECT lost FROM device_inventory WHERE device_id = ?", (device_id,)).fetchone()
        return bool(row and row["lost"])


def device_owned(tenant_id: str, device_id: str) -> bool:
    with get_conn() as conn:
        return conn.execute(
            "SELECT 1 FROM devices WHERE device_id = ? AND tenant_id = ?", (device_id, tenant_id)
        ).fetchone() is not None


def ensure_dev_device(device_id: str, token: str) -> dict | None:
    """Robot login. Registered robots use their /v1/register token; returns
    tenant_id None when the robot is registered but not paired yet.
    test-token works only in dev mode (ELEVEN_ALLOW_TEST_TOKEN=1)."""
    if token != TEST_TOKEN:
        with get_conn() as conn:
            inv = conn.execute("SELECT token_hash, lost FROM device_inventory WHERE device_id = ?", (device_id,)).fetchone()
            if not inv or inv["lost"] or not inv["token_hash"] or not hmac.compare_digest(inv["token_hash"], _sha(token)):
                return None
            row = conn.execute("SELECT * FROM devices WHERE device_id = ?", (device_id,)).fetchone()
            return dict(row) if row else {"device_id": device_id, "tenant_id": None}
    if not ALLOW_TEST_TOKEN:
        return None
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM devices WHERE device_id = ?", (device_id,)).fetchone()
        if row:
            return dict(row) if row["device_token"] == TEST_TOKEN else None
        if conn.execute("SELECT 1 FROM device_inventory WHERE device_id = ?", (device_id,)).fetchone():
            return None  # a factory-registered robot never logs in with test-token
        # Dev mode: bind a new test robot to the first registered account (never create one)
        ten = conn.execute("SELECT tenant_id FROM tenants ORDER BY created_at ASC LIMIT 1").fetchone()
        if not ten:
            return None
        conn.execute(
            "INSERT INTO devices (device_id, tenant_id, name, device_token) VALUES (?, ?, ?, ?)",
            (device_id, ten["tenant_id"], f"Eleven ({device_id})", token),
        )
        return dict(conn.execute("SELECT * FROM devices WHERE device_id = ?", (device_id,)).fetchone())


def list_devices(tenant_id: str) -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT d.*, COALESCE(i.lost, 0) AS lost FROM devices d LEFT JOIN device_inventory i USING (device_id) "
            "WHERE d.tenant_id = ? ORDER BY d.last_seen DESC",
            (tenant_id,),
        ).fetchall()
        return [dict(r) for r in rows]


def update_device_telemetry(device_id: str, online: bool, rssi: int | None = None, heap: int | None = None, uptime: int | None = None, fw: str | None = None) -> None:
    now = int(time.time())
    with get_conn() as conn:
        if rssi is not None and heap is not None and uptime is not None:
            conn.execute(
                "UPDATE devices SET online = ?, rssi = ?, heap = ?, uptime = ?, last_seen = ? WHERE device_id = ?",
                (1 if online else 0, rssi, heap, uptime, now, device_id),
            )
        elif fw is not None:
            conn.execute(
                "UPDATE devices SET online = ?, fw_version = ?, last_seen = ? WHERE device_id = ?",
                (1 if online else 0, fw, now, device_id),
            )
        else:
            conn.execute(
                "UPDATE devices SET online = ?, last_seen = ? WHERE device_id = ?",
                (1 if online else 0, now, device_id),
            )


def set_device_audio_state(tenant_id: str, device_id: str, volume: int | None = None, muted: bool | None = None) -> dict | None:
    with get_conn() as conn:
        if volume is not None:
            conn.execute("UPDATE devices SET volume = ? WHERE device_id = ? AND tenant_id = ?", (max(0, min(100, volume)), device_id, tenant_id))
        if muted is not None:
            conn.execute("UPDATE devices SET muted = ? WHERE device_id = ? AND tenant_id = ?", (1 if muted else 0, device_id, tenant_id))
        row = conn.execute("SELECT * FROM devices WHERE device_id = ? AND tenant_id = ?", (device_id, tenant_id)).fetchone()
        return dict(row) if row else None


def add_conversation(tenant_id: str, device_id: str, user_text: str, reply_text: str, intent: str = "chat") -> None:
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO conversations (tenant_id, device_id, user_text, reply_text, intent, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (tenant_id, device_id, user_text, reply_text, intent, int(time.time())),
        )


def get_recent_conversations(tenant_id: str, limit: int = 10) -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM conversations WHERE tenant_id = ? ORDER BY id DESC LIMIT ?",
            (tenant_id, limit),
        ).fetchall()
        return [dict(r) for r in reversed(rows)]


def clear_conversations(tenant_id: str) -> None:
    with get_conn() as conn:
        conn.execute("DELETE FROM conversations WHERE tenant_id = ?", (tenant_id,))


def create_alarm(tenant_id: str, device_id: str, kind: str, label: str, trigger_at: int, repeat_daily: bool = False) -> dict:
    aid = "alm_" + secrets.token_hex(5)
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO alarms (id, tenant_id, device_id, kind, label, trigger_at, repeat_daily) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (aid, tenant_id, device_id, kind, label, trigger_at, 1 if repeat_daily else 0),
        )
        return dict(conn.execute("SELECT * FROM alarms WHERE id = ?", (aid,)).fetchone())


def list_alarms(tenant_id: str) -> list[dict]:
    with get_conn() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM alarms WHERE tenant_id = ? ORDER BY trigger_at ASC", (tenant_id,)).fetchall()]


def delete_alarm(tenant_id: str, alarm_id: str) -> str | None:
    """Returns the robot the alarm was on (to resend its list), None if not found."""
    with get_conn() as conn:
        row = conn.execute("SELECT device_id FROM alarms WHERE id = ? AND tenant_id = ?", (alarm_id, tenant_id)).fetchone()
        conn.execute("DELETE FROM alarms WHERE id = ? AND tenant_id = ?", (alarm_id, tenant_id))
        return row["device_id"] if row else None


ROBOT_ALARM_MAX = 20  # what the robot keeps in NVS


def robot_alarms(device_id: str) -> list[dict]:
    """Upcoming alarms the robot saves, so it can ring them without internet."""
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT id, kind, label, trigger_at, repeat_daily FROM alarms "
            "WHERE device_id = ? AND enabled = 1 AND fired = 0 ORDER BY trigger_at LIMIT ?",
            (device_id, ROBOT_ALARM_MAX),
        ).fetchall()
    return [{"id": r["id"], "at": r["trigger_at"], "label": r["label"][:40], "kind": r["kind"], "daily": bool(r["repeat_daily"])} for r in rows]


def create_routine(tenant_id: str, device_id: str, name: str, trigger_time: str, actions: list[dict]) -> dict:
    rid = "rtn_" + secrets.token_hex(5)
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO routines (id, tenant_id, device_id, name, trigger_time, actions_json) VALUES (?, ?, ?, ?, ?, ?)",
            (rid, tenant_id, device_id, name, trigger_time, json.dumps(actions)),
        )
        return dict(conn.execute("SELECT * FROM routines WHERE id = ?", (rid,)).fetchone())


def list_routines(tenant_id: str) -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM routines WHERE tenant_id = ?", (tenant_id,)).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["actions"] = json.loads(d.pop("actions_json", "[]"))
            out.append(d)
        return out


def toggle_routine(tenant_id: str, routine_id: str, enabled: bool) -> None:
    with get_conn() as conn:
        conn.execute("UPDATE routines SET enabled = ? WHERE id = ? AND tenant_id = ?", (1 if enabled else 0, routine_id, tenant_id))


def delete_routine(tenant_id: str, routine_id: str) -> None:
    with get_conn() as conn:
        conn.execute("DELETE FROM routines WHERE id = ? AND tenant_id = ?", (routine_id, tenant_id))


def add_list_item(tenant_id: str, text: str, list_name: str = "shopping") -> dict:
    with get_conn() as conn:
        cur = conn.execute(
            "INSERT INTO list_items (tenant_id, list_name, text, created_at) VALUES (?, ?, ?, ?)",
            (tenant_id, list_name, text, int(time.time())),
        )
        return dict(conn.execute("SELECT * FROM list_items WHERE id = ?", (cur.lastrowid,)).fetchone())


def get_list_items(tenant_id: str) -> list[dict]:
    with get_conn() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM list_items WHERE tenant_id = ? ORDER BY id DESC", (tenant_id,)).fetchall()]


def toggle_list_item(tenant_id: str, item_id: int, done: bool) -> None:
    with get_conn() as conn:
        conn.execute("UPDATE list_items SET done = ? WHERE id = ? AND tenant_id = ?", (1 if done else 0, item_id, tenant_id))


def delete_list_item(tenant_id: str, item_id: int) -> None:
    with get_conn() as conn:
        conn.execute("DELETE FROM list_items WHERE id = ? AND tenant_id = ?", (item_id, tenant_id))


def upsert_mesh_node(tenant_id: str, gateway_device_id: str, node_id: str, name: str, protocol: str, hops: int = 1, rssi: int = -65, battery: int = 100) -> dict | None:
    """Returns None if node_id already belongs to another account."""
    now = int(time.time())
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO mesh_nodes (node_id, tenant_id, gateway_device_id, name, protocol, hops, rssi, battery, online, last_seen)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?)
            ON CONFLICT(node_id) DO UPDATE SET
                gateway_device_id=excluded.gateway_device_id,
                name=excluded.name, protocol=excluded.protocol, hops=excluded.hops,
                rssi=excluded.rssi, battery=excluded.battery, online=1, last_seen=excluded.last_seen
            WHERE mesh_nodes.tenant_id = excluded.tenant_id
            """,
            (node_id, tenant_id, gateway_device_id, name, protocol, hops, rssi, battery, now),
        )
        row = conn.execute("SELECT * FROM mesh_nodes WHERE node_id = ? AND tenant_id = ?", (node_id, tenant_id)).fetchone()
        return dict(row) if row else None


def list_mesh_nodes(tenant_id: str) -> list[dict]:
    with get_conn() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM mesh_nodes WHERE tenant_id = ? ORDER BY hops ASC, rssi DESC", (tenant_id,)).fetchall()]


def list_smart_devices(tenant_id: str) -> list[dict]:
    with get_conn() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM smart_devices WHERE tenant_id = ?", (tenant_id,)).fetchall()]


def toggle_smart_device(tenant_id: str, smart_id: str, state_on: bool) -> dict | None:
    with get_conn() as conn:
        conn.execute("UPDATE smart_devices SET state_on = ? WHERE id = ? AND tenant_id = ?", (1 if state_on else 0, smart_id, tenant_id))
        row = conn.execute("SELECT * FROM smart_devices WHERE id = ? AND tenant_id = ?", (smart_id, tenant_id)).fetchone()
        return dict(row) if row else None


def get_setting(key: str, default=None):
    with get_conn() as conn:
        row = conn.execute("SELECT value FROM app_settings WHERE key = ?", (key,)).fetchone()
    return json.loads(row["value"]) if row else default


def set_setting(key: str, value) -> None:
    with get_conn() as conn:
        conn.execute("INSERT INTO app_settings(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                     (key, json.dumps(value)))


# ---------- Super admin ----------
def admin_overview() -> dict:
    day_ago = int(time.time()) - 86400
    with get_conn() as conn:
        one = lambda q, *a: conn.execute(q, a).fetchone()[0]  # noqa: E731
        return {
            "users": one("SELECT COUNT(*) FROM tenants"),
            "robots_made": one("SELECT COUNT(*) FROM device_inventory"),
            "robots_paired": one("SELECT COUNT(*) FROM devices"),
            "robots_online": one("SELECT COUNT(*) FROM devices WHERE online = 1"),
            "robots_lost": one("SELECT COUNT(*) FROM device_inventory WHERE lost = 1"),
            "turns_24h": one("SELECT COUNT(*) FROM conversations WHERE created_at >= ?", day_ago),
            "active_users_24h": one("SELECT COUNT(DISTINCT tenant_id) FROM conversations WHERE created_at >= ?", day_ago),
        }


def usage_by_day(days: int = 14) -> list[dict]:
    """Voice turns per India-time day, oldest first."""
    since = int(time.time()) - days * 86400
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT date(created_at + 19800, 'unixepoch') AS day, COUNT(*) AS turns, "
            "COUNT(DISTINCT tenant_id) AS users FROM conversations WHERE created_at >= ? GROUP BY day ORDER BY day",
            (since,),
        ).fetchall()
    return [dict(r) for r in rows]


def admin_users(limit: int = 500) -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT t.tenant_id, t.email, t.owner_name, t.home_city, t.created_at, "
            "(SELECT COUNT(*) FROM devices d WHERE d.tenant_id = t.tenant_id) AS robots, "
            "(SELECT MAX(created_at) FROM conversations c WHERE c.tenant_id = t.tenant_id) AS last_active "
            "FROM tenants t ORDER BY t.created_at DESC LIMIT ?", (limit,)
        ).fetchall()
    return [dict(r) for r in rows]


def admin_robots(limit: int = 1000) -> list[dict]:
    """Every robot: factory-made ones (inventory) and dev robots that only exist as paired devices."""
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT i.device_id, i.lost, i.created_at AS made_at, (i.token_hash != '') AS registered, "
            "d.name, d.fw_version, d.online, d.last_seen, d.rssi, t.email AS owner "
            "FROM device_inventory i LEFT JOIN devices d ON d.device_id = i.device_id "
            "LEFT JOIN tenants t ON t.tenant_id = d.tenant_id "
            "UNION ALL "
            "SELECT d.device_id, 0, NULL, 1, d.name, d.fw_version, d.online, d.last_seen, d.rssi, t.email "
            "FROM devices d LEFT JOIN tenants t ON t.tenant_id = d.tenant_id "
            "WHERE d.device_id NOT IN (SELECT device_id FROM device_inventory) "
            "ORDER BY device_id LIMIT ?", (limit,)
        ).fetchall()
    return [dict(r) for r in rows]


def admin_set_lost(device_id: str, lost: bool) -> bool:
    """Support: block or unblock any factory-registered robot."""
    with get_conn() as conn:
        return conn.execute("UPDATE device_inventory SET lost = ?, pair_code = '' WHERE device_id = ?",
                            (int(lost), device_id)).rowcount == 1


def list_releases() -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute("SELECT version, sha256, size, created_at FROM firmware_releases").fetchall()
    return sorted((dict(r) for r in rows), key=lambda r: version_key(r["version"]), reverse=True)


APP_SLOT_BYTES = 0x600000  # partitions.csv app0/app1


def publish_release(data: bytes, version: str) -> dict:
    """Check and store an OTA build. Raises ValueError with the reason."""
    version = version.strip()
    if not version_key(version):
        raise ValueError(f"bad version {version!r}, use numbers like 0.2.0")
    if not data or data[0] != 0xE9:
        raise ValueError("not an ESP32 app image (first byte must be 0xE9): use the app .bin, not the merged one")
    if len(data) > APP_SLOT_BYTES:
        raise ValueError("image bigger than the 6 MB app slot")
    latest = latest_release()
    if latest and version_key(version) <= version_key(latest["version"]):
        raise ValueError(f"version must be higher than {latest['version']}")
    os.makedirs(RELEASES_DIR, exist_ok=True)
    tmp = os.path.join(RELEASES_DIR, f".{version}.bin.tmp")
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, os.path.join(RELEASES_DIR, f"{version}.bin"))
    sha = hashlib.sha256(data).hexdigest()
    add_release(version, sha, len(data))
    return {"version": version, "sha256": sha, "size": len(data)}


# ---------- Personal memory (facts the owner asked the robot to remember) ----------
MEMORY_MAX = 50


def list_memories(tenant_id: str) -> list[dict]:
    with get_conn() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT id, text, created_at FROM memories WHERE tenant_id = ? ORDER BY id", (tenant_id,))]


def add_memory(tenant_id: str, text: str) -> dict | None:
    """None when full."""
    with get_conn() as conn:
        if conn.execute("SELECT COUNT(*) FROM memories WHERE tenant_id = ?", (tenant_id,)).fetchone()[0] >= MEMORY_MAX:
            return None
        cur = conn.execute("INSERT INTO memories (tenant_id, text, created_at) VALUES (?, ?, ?)",
                           (tenant_id, text, int(time.time())))
        return {"id": cur.lastrowid, "text": text}


def delete_memory(tenant_id: str, memory_id: int) -> bool:
    with get_conn() as conn:
        return conn.execute("DELETE FROM memories WHERE id = ? AND tenant_id = ?", (memory_id, tenant_id)).rowcount == 1


# ---------- Family circle and robot-to-robot messages ----------
def circle_invite(from_tenant: str, email: str) -> None:
    """Silently does nothing for unknown emails, so accounts cannot be discovered."""
    with get_conn() as conn:
        row = conn.execute("SELECT tenant_id FROM tenants WHERE email = ?", (email.lower().strip(),)).fetchone()
        if not row or row["tenant_id"] == from_tenant:
            return
        to = row["tenant_id"]
        if conn.execute("SELECT 1 FROM circle WHERE from_tenant = ? AND to_tenant = ?", (to, from_tenant)).fetchone():
            # they already invited us: inviting back accepts
            conn.execute("UPDATE circle SET accepted = 1 WHERE from_tenant = ? AND to_tenant = ?", (to, from_tenant))
            return
        conn.execute("INSERT OR IGNORE INTO circle (from_tenant, to_tenant, created_at) VALUES (?, ?, ?)",
                     (from_tenant, to, int(time.time())))


def circle_accept(tenant_id: str, inviter: str) -> bool:
    with get_conn() as conn:
        return conn.execute("UPDATE circle SET accepted = 1 WHERE from_tenant = ? AND to_tenant = ?",
                            (inviter, tenant_id)).rowcount == 1


def circle_remove(tenant_id: str, other: str) -> bool:
    """Leave, decline or cancel, from either side."""
    with get_conn() as conn:
        return conn.execute(
            "DELETE FROM circle WHERE (from_tenant = ? AND to_tenant = ?) OR (from_tenant = ? AND to_tenant = ?)",
            (tenant_id, other, other, tenant_id)).rowcount > 0


def circle_view(tenant_id: str) -> dict:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT c.from_tenant, c.to_tenant, c.accepted, t.tenant_id AS other, t.owner_name, t.email "
            "FROM circle c JOIN tenants t ON t.tenant_id = CASE WHEN c.from_tenant = ? THEN c.to_tenant ELSE c.from_tenant END "
            "WHERE c.from_tenant = ? OR c.to_tenant = ?", (tenant_id, tenant_id, tenant_id)).fetchall()
    out = {"members": [], "incoming": [], "outgoing": []}
    for r in rows:
        item = {"tenant_id": r["other"], "name": r["owner_name"], "email": r["email"]}
        if r["accepted"]:
            out["members"].append(item)
        elif r["to_tenant"] == tenant_id:
            out["incoming"].append(item)
        else:
            out["outgoing"].append(item)
    return out


MESSAGE_QUEUE_MAX = 20


def queue_message(device_id: str, from_name: str, text: str) -> int:
    with get_conn() as conn:
        cur = conn.execute("INSERT INTO robot_messages (to_device, from_name, text, created_at) VALUES (?, ?, ?, ?)",
                           (device_id, from_name, text, int(time.time())))
        conn.execute("DELETE FROM robot_messages WHERE to_device = ? AND id NOT IN "
                     "(SELECT id FROM robot_messages WHERE to_device = ? ORDER BY id DESC LIMIT ?)",
                     (device_id, device_id, MESSAGE_QUEUE_MAX))
        return cur.lastrowid


def pending_messages(device_id: str) -> list[dict]:
    with get_conn() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM robot_messages WHERE to_device = ? ORDER BY id", (device_id,))]


def delete_message(message_id: int) -> None:
    with get_conn() as conn:
        conn.execute("DELETE FROM robot_messages WHERE id = ?", (message_id,))


# ---------- Account: password, reset, delete, export ----------
def password_stamp(tenant_id: str) -> str:
    """Changes whenever the password does; logins carry it so old ones stop working."""
    with get_conn() as conn:
        row = conn.execute("SELECT password_hash FROM tenants WHERE tenant_id = ?", (tenant_id,)).fetchone()
    return hashlib.sha256(row["password_hash"].encode()).hexdigest()[:16] if row else ""


def set_password(tenant_id: str, password: str) -> None:
    with get_conn() as conn:
        conn.execute("UPDATE tenants SET password_hash = ? WHERE tenant_id = ?", (_hash_password(password), tenant_id))
        conn.execute("DELETE FROM password_resets WHERE tenant_id = ?", (tenant_id,))


def check_password(tenant_id: str, password: str) -> bool:
    with get_conn() as conn:
        row = conn.execute("SELECT password_hash FROM tenants WHERE tenant_id = ?", (tenant_id,)).fetchone()
    return bool(row) and verify_password(password, row["password_hash"])


RESET_TTL = 30 * 60


def new_password_reset(email: str) -> tuple[dict, str] | None:
    """(tenant, token) to email, or None (unknown email, or one sent in the last minute)."""
    now = int(time.time())
    with get_conn() as conn:
        row = conn.execute("SELECT tenant_id, email, owner_name FROM tenants WHERE email = ?", (email.lower().strip(),)).fetchone()
        if not row:
            return None
        last = conn.execute("SELECT created_at FROM password_resets WHERE tenant_id = ?", (row["tenant_id"],)).fetchone()
        if last and now - last["created_at"] < 60:
            return None
        token = secrets.token_urlsafe(32)
        conn.execute("INSERT OR REPLACE INTO password_resets (tenant_id, token_hash, expires, created_at) VALUES (?, ?, ?, ?)",
                     (row["tenant_id"], _sha(token), now + RESET_TTL, now))
    return dict(row), token


def use_password_reset(token: str, password: str) -> bool:
    with get_conn() as conn:
        row = conn.execute("SELECT tenant_id FROM password_resets WHERE token_hash = ? AND expires > ?",
                           (_sha(token), int(time.time()))).fetchone()
    if not row:
        return False
    set_password(row["tenant_id"], password)  # also removes the token: one use
    return True


def delete_tenant(tenant_id: str) -> list[str]:
    """Delete the account and everything in it. Returns its robot IDs (to disconnect).
    Factory robots stay in the inventory, unpaired, so they can be paired again."""
    with get_conn() as conn:
        dids = [r["device_id"] for r in conn.execute("SELECT device_id FROM devices WHERE tenant_id = ?", (tenant_id,))]
        conn.execute("DELETE FROM tenants WHERE tenant_id = ?", (tenant_id,))
    return dids


def export_tenant(tenant_id: str) -> dict:
    """Everything stored for this account, without passwords or robot tokens."""
    with get_conn() as conn:
        rows = lambda q, *a: [dict(r) for r in conn.execute(q, a)]  # noqa: E731
        account = rows("SELECT tenant_id, email, owner_name, home_city, tts_voice, persona_prompt, created_at "
                       "FROM tenants WHERE tenant_id = ?", tenant_id)
        return {
            "account": account[0] if account else None,
            "robots": rows("SELECT device_id, name, fw_version, volume, muted, last_seen FROM devices WHERE tenant_id = ?", tenant_id),
            "conversations": rows("SELECT device_id, user_text, reply_text, intent, created_at FROM conversations "
                                  "WHERE tenant_id = ? ORDER BY id", tenant_id),
            "alarms": rows("SELECT device_id, kind, label, trigger_at, repeat_daily, enabled, fired FROM alarms WHERE tenant_id = ?", tenant_id),
            "routines": rows("SELECT * FROM routines WHERE tenant_id = ?", tenant_id),
            "lists": rows("SELECT list_name, text, created_at FROM list_items WHERE tenant_id = ?", tenant_id),
            "memories": rows("SELECT text, created_at FROM memories WHERE tenant_id = ?", tenant_id),
            "smart_devices": rows("SELECT * FROM smart_devices WHERE tenant_id = ?", tenant_id),
            "mesh_nodes": rows("SELECT * FROM mesh_nodes WHERE tenant_id = ?", tenant_id),
            "circle": rows("SELECT t.email, c.accepted, c.created_at FROM circle c JOIN tenants t ON t.tenant_id = "
                           "CASE WHEN c.from_tenant = ? THEN c.to_tenant ELSE c.from_tenant END "
                           "WHERE c.from_tenant = ? OR c.to_tenant = ?", tenant_id, tenant_id, tenant_id),
        }
