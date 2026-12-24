"""Multi-tenant SQLite persistence for Eleven Platform (Alexa-style Backend)."""

import hashlib
import hmac
import json
import os
import re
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


WARRANTY = int(os.environ.get("HARIKSON_WARRANTY_DAYS", "365")) * 86400  # from the first pairing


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

            -- What it noticed by itself and the person did not want: only a fingerprint, so it is not noticed again
            CREATE TABLE IF NOT EXISTS memory_no (
                tenant_id TEXT NOT NULL,
                profile_id INTEGER NOT NULL,
                hash TEXT NOT NULL,
                PRIMARY KEY (tenant_id, profile_id, hash),
                FOREIGN KEY (tenant_id) REFERENCES tenants(tenant_id) ON DELETE CASCADE
            );

            -- Circles: named groups of accounts (friends, family, a graduation batch)
            CREATE TABLE IF NOT EXISTS circles (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                kind TEXT NOT NULL DEFAULT 'friends',   -- friends | graduation
                college TEXT NOT NULL DEFAULT '',
                batch TEXT NOT NULL DEFAULT '',
                grad_year INTEGER NOT NULL DEFAULT 0,
                invite_code TEXT NOT NULL UNIQUE,
                created_at INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS circle_members (
                circle_id TEXT NOT NULL,
                tenant_id TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'member',    -- owner | admin | member
                muted INTEGER NOT NULL DEFAULT 0,       -- 1 = messages wait in the inbox, not announced
                device_id TEXT,                         -- robot that announces this circle (NULL = any)
                joined_at INTEGER NOT NULL,
                PRIMARY KEY (circle_id, tenant_id),
                FOREIGN KEY (circle_id) REFERENCES circles(id) ON DELETE CASCADE,
                FOREIGN KEY (tenant_id) REFERENCES tenants(tenant_id) ON DELETE CASCADE
            );
            CREATE INDEX IF NOT EXISTS idx_circle_members_tenant ON circle_members(tenant_id);
            CREATE TABLE IF NOT EXISTS user_blocks (
                tenant_id TEXT NOT NULL,
                blocked TEXT NOT NULL,
                created_at INTEGER NOT NULL,
                PRIMARY KEY (tenant_id, blocked),
                FOREIGN KEY (tenant_id) REFERENCES tenants(tenant_id) ON DELETE CASCADE,
                FOREIGN KEY (blocked) REFERENCES tenants(tenant_id) ON DELETE CASCADE
            );

            -- Messages: between Circle members, or between robots of one account (to_device set)
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                to_tenant TEXT NOT NULL,
                to_device TEXT,
                from_tenant TEXT,
                from_name TEXT NOT NULL,
                circle_id TEXT,
                text TEXT NOT NULL,
                created_at INTEGER NOT NULL,
                heard INTEGER NOT NULL DEFAULT 0,
                FOREIGN KEY (to_tenant) REFERENCES tenants(tenant_id) ON DELETE CASCADE
            );
            CREATE INDEX IF NOT EXISTS idx_messages_to ON messages(to_tenant, heard);

            -- Robot history: made, registered, paired, unpaired, reset, lost, found, firmware
            CREATE TABLE IF NOT EXISTS device_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                device_id TEXT NOT NULL,
                event TEXT NOT NULL,
                detail TEXT NOT NULL DEFAULT '',
                at INTEGER NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_device_events ON device_events(device_id);

            CREATE TABLE IF NOT EXISTS password_resets (
                tenant_id TEXT PRIMARY KEY,
                token_hash TEXT NOT NULL,
                expires INTEGER NOT NULL,
                created_at INTEGER NOT NULL,
                FOREIGN KEY (tenant_id) REFERENCES tenants(tenant_id) ON DELETE CASCADE
            );

            -- Plan purchases through Cashfree (prices GST-inclusive)
            CREATE TABLE IF NOT EXISTS payments (
                order_id TEXT PRIMARY KEY,
                tenant_id TEXT NOT NULL,
                plan_id TEXT NOT NULL,
                plan_name TEXT NOT NULL,
                days INTEGER NOT NULL,
                amount REAL NOT NULL,
                status TEXT NOT NULL DEFAULT 'created',   -- created | paid | refunded | failed
                invoice_no TEXT NOT NULL DEFAULT '',
                customer_state TEXT NOT NULL DEFAULT '',
                created_at INTEGER NOT NULL,
                paid_at INTEGER NOT NULL DEFAULT 0,
                note TEXT NOT NULL DEFAULT '',
                FOREIGN KEY (tenant_id) REFERENCES tenants(tenant_id) ON DELETE CASCADE
            );
            CREATE INDEX IF NOT EXISTS idx_payments_tenant ON payments(tenant_id);

            -- Family members on one account. profile_id 0 everywhere = the shared household.
            CREATE TABLE IF NOT EXISTS profiles (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tenant_id TEXT NOT NULL,
                name TEXT NOT NULL,
                role TEXT NOT NULL,               -- owner | adult | minor
                pin_hash TEXT NOT NULL,
                can_message INTEGER NOT NULL DEFAULT 0,  -- minors: guardian allows messages to Circles
                quiet_start TEXT NOT NULL DEFAULT '',
                quiet_end TEXT NOT NULL DEFAULT '',
                created_at INTEGER NOT NULL,
                FOREIGN KEY (tenant_id) REFERENCES tenants(tenant_id) ON DELETE CASCADE
            );
            CREATE INDEX IF NOT EXISTS idx_profiles_tenant ON profiles(tenant_id);

            -- Shared Memory Vault: files on disk under VAULT_DIR/<circle>/<id>; rows stay when the uploader leaves
            CREATE TABLE IF NOT EXISTS vault_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                circle_id TEXT NOT NULL,
                tenant_id TEXT NOT NULL,          -- uploader (no FK: kept after they leave or delete the account)
                by_name TEXT NOT NULL,
                kind TEXT NOT NULL,               -- photo | video | voice | note
                mime TEXT NOT NULL DEFAULT '',
                size INTEGER NOT NULL DEFAULT 0,
                caption TEXT NOT NULL DEFAULT '',
                taken_at INTEGER NOT NULL,        -- timeline date
                unlock_at INTEGER NOT NULL DEFAULT 0,  -- time capsule
                archived INTEGER NOT NULL DEFAULT 0,
                deleted_at INTEGER NOT NULL DEFAULT 0, -- recoverable for 30 days
                created_at INTEGER NOT NULL,
                FOREIGN KEY (circle_id) REFERENCES circles(id) ON DELETE CASCADE
            );
            CREATE INDEX IF NOT EXISTS idx_vault_circle ON vault_items(circle_id, taken_at);
            CREATE TABLE IF NOT EXISTS vault_comments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                item_id INTEGER NOT NULL,
                tenant_id TEXT NOT NULL,
                by_name TEXT NOT NULL,
                text TEXT NOT NULL,
                created_at INTEGER NOT NULL,
                FOREIGN KEY (item_id) REFERENCES vault_items(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS vault_reactions (
                item_id INTEGER NOT NULL,
                tenant_id TEXT NOT NULL,
                emoji TEXT NOT NULL,
                PRIMARY KEY (item_id, tenant_id),
                FOREIGN KEY (item_id) REFERENCES vault_items(id) ON DELETE CASCADE
            );
            -- Birthdays and anniversaries announced to the whole circle
            CREATE TABLE IF NOT EXISTS circle_dates (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                circle_id TEXT NOT NULL,
                tenant_id TEXT NOT NULL,
                label TEXT NOT NULL,
                month INTEGER NOT NULL,
                day INTEGER NOT NULL,
                FOREIGN KEY (circle_id) REFERENCES circles(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS polls (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                circle_id TEXT NOT NULL,
                tenant_id TEXT NOT NULL,
                question TEXT NOT NULL,
                options_json TEXT NOT NULL,
                closes_at INTEGER NOT NULL,
                created_at INTEGER NOT NULL,
                FOREIGN KEY (circle_id) REFERENCES circles(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS poll_votes (
                poll_id INTEGER NOT NULL,
                tenant_id TEXT NOT NULL,
                choice INTEGER NOT NULL,
                PRIMARY KEY (poll_id, tenant_id),
                FOREIGN KEY (poll_id) REFERENCES polls(id) ON DELETE CASCADE
            );

            -- Help, reports, appeals and returns (RMA) are all tickets
            CREATE TABLE IF NOT EXISTS tickets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tenant_id TEXT NOT NULL,
                category TEXT NOT NULL,                  -- help | robot | billing | return | report | appeal
                subject TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'open',     -- open (waits for support) | answered | closed
                device_id TEXT NOT NULL DEFAULT '',
                rma_status TEXT NOT NULL DEFAULT '',     -- requested | approved | received | repaired | replaced | refused
                replacement_id TEXT NOT NULL DEFAULT '',
                about_tenant TEXT NOT NULL DEFAULT '',   -- report: who, which circle, which vault item
                circle_id TEXT NOT NULL DEFAULT '',
                item_id INTEGER NOT NULL DEFAULT 0,
                created_at INTEGER NOT NULL,
                updated_at INTEGER NOT NULL,
                FOREIGN KEY (tenant_id) REFERENCES tenants(tenant_id) ON DELETE CASCADE
            );
            CREATE INDEX IF NOT EXISTS idx_tickets ON tickets(tenant_id, id);
            CREATE TABLE IF NOT EXISTS ticket_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ticket_id INTEGER NOT NULL,
                from_support INTEGER NOT NULL DEFAULT 0,
                text TEXT NOT NULL,
                at INTEGER NOT NULL,
                FOREIGN KEY (ticket_id) REFERENCES tickets(id) ON DELETE CASCADE
            );
            CREATE INDEX IF NOT EXISTS idx_ticket_messages ON ticket_messages(ticket_id);

            -- "Buy now" on the website: people to call when robots are ready. Oldest first
            CREATE TABLE IF NOT EXISTS leads (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                phone TEXT NOT NULL UNIQUE,              -- 10 digits, India
                name TEXT NOT NULL,
                city TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'new',      -- new | contacted | sold | no
                created_at INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS announcements (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                kind TEXT NOT NULL,                      -- news | maintenance | incident
                title TEXT NOT NULL,
                text TEXT NOT NULL,
                active INTEGER NOT NULL DEFAULT 1,
                created_at INTEGER NOT NULL,
                updated_at INTEGER NOT NULL
            );

            -- What admins did, and security events. No foreign key: it outlives the account.
            CREATE TABLE IF NOT EXISTS audit (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                at INTEGER NOT NULL,
                actor TEXT NOT NULL,
                action TEXT NOT NULL,
                detail TEXT NOT NULL DEFAULT '',
                ip TEXT NOT NULL DEFAULT '',
                ok INTEGER NOT NULL DEFAULT 1
            );

            CREATE TABLE IF NOT EXISTS ai_usage (
                day TEXT NOT NULL,
                tenant_id TEXT NOT NULL,                 -- '' = the system itself
                model TEXT NOT NULL,                     -- llm model, or stt:provider / tts:provider
                calls INTEGER NOT NULL DEFAULT 0,
                errors INTEGER NOT NULL DEFAULT 0,
                units_in REAL NOT NULL DEFAULT 0,        -- tokens in | seconds heard | characters spoken
                units_out REAL NOT NULL DEFAULT 0,       -- tokens out
                PRIMARY KEY (day, tenant_id, model)
            );

            CREATE TABLE IF NOT EXISTS push_subs (
                endpoint TEXT PRIMARY KEY,
                tenant_id TEXT NOT NULL,
                p256dh TEXT NOT NULL,
                auth TEXT NOT NULL,
                created_at INTEGER NOT NULL,
                FOREIGN KEY (tenant_id) REFERENCES tenants(tenant_id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS calls (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tenant_id TEXT NOT NULL,
                peer TEXT NOT NULL,
                direction TEXT NOT NULL,
                result TEXT NOT NULL,
                started_at INTEGER NOT NULL,
                seconds INTEGER NOT NULL DEFAULT 0,
                FOREIGN KEY (tenant_id) REFERENCES tenants(tenant_id) ON DELETE CASCADE
            );
            CREATE INDEX IF NOT EXISTS idx_calls_tenant ON calls (tenant_id, id);

            -- One row per robot and update: how the rollout goes
            CREATE TABLE IF NOT EXISTS ota_status (
                device_id TEXT NOT NULL,
                version TEXT NOT NULL,
                state TEXT NOT NULL,                     -- offered | downloading | updated | failed
                fails INTEGER NOT NULL DEFAULT 0,
                at INTEGER NOT NULL,
                PRIMARY KEY (device_id, version)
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

            -- What we sell. The app shows only the buttons a model can do (caps)
            CREATE TABLE IF NOT EXISTS products (
                model TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                kind TEXT NOT NULL DEFAULT 'robot',     -- robot | plug | pump | light | gate
                caps_json TEXT NOT NULL DEFAULT '[]',
                default_name TEXT NOT NULL DEFAULT '',
                blocked_json TEXT NOT NULL DEFAULT '[]', -- names customers may not give it
                photo TEXT NOT NULL DEFAULT '',          -- small data: image
                created_at INTEGER NOT NULL
            );

            -- One robot, several phones: an invite makes a profile linked to the other person's own account
            CREATE TABLE IF NOT EXISTS home_invites (
                code TEXT PRIMARY KEY,
                tenant_id TEXT NOT NULL,
                name TEXT NOT NULL,
                role TEXT NOT NULL,                      -- adult | minor
                expires INTEGER NOT NULL,
                FOREIGN KEY (tenant_id) REFERENCES tenants(tenant_id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS notifications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tenant_id TEXT NOT NULL,
                title TEXT NOT NULL,
                body TEXT NOT NULL,
                url TEXT NOT NULL,
                urgent INTEGER NOT NULL DEFAULT 0,
                seen INTEGER NOT NULL DEFAULT 0,
                at INTEGER NOT NULL,
                FOREIGN KEY (tenant_id) REFERENCES tenants(tenant_id) ON DELETE CASCADE
            );
            CREATE INDEX IF NOT EXISTS idx_notifications ON notifications(tenant_id, id);

            -- Personal goals of one account (not of the home)
            CREATE TABLE IF NOT EXISTS goals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tenant_id TEXT NOT NULL,
                day TEXT NOT NULL,                       -- YYYY-MM-DD, India time
                text TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT '',         -- '' | yes | partly | no
                FOREIGN KEY (tenant_id) REFERENCES tenants(tenant_id) ON DELETE CASCADE
            );
            CREATE INDEX IF NOT EXISTS idx_goals ON goals(tenant_id, day);

            -- Whom Emergency help alerts, in order. account_id: gets the alert; phone: a number to tap and call
            CREATE TABLE IF NOT EXISTS contact_names (  -- what one account calls another; only they see it
                tenant_id TEXT NOT NULL,
                other_id TEXT NOT NULL,
                name TEXT NOT NULL,
                PRIMARY KEY (tenant_id, other_id),
                FOREIGN KEY (tenant_id) REFERENCES tenants(tenant_id) ON DELETE CASCADE,
                FOREIGN KEY (other_id) REFERENCES tenants(tenant_id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS people_links (  -- two accounts that may call and write to each other, once accepted
                tenant_id TEXT NOT NULL,                -- who asked
                other_id TEXT NOT NULL,
                accepted INTEGER NOT NULL DEFAULT 0,
                at INTEGER NOT NULL,
                PRIMARY KEY (tenant_id, other_id),
                FOREIGN KEY (tenant_id) REFERENCES tenants(tenant_id) ON DELETE CASCADE,
                FOREIGN KEY (other_id) REFERENCES tenants(tenant_id) ON DELETE CASCADE
            );
            CREATE INDEX IF NOT EXISTS idx_links_other ON people_links(other_id);
            CREATE TABLE IF NOT EXISTS emergency_contacts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tenant_id TEXT NOT NULL,
                name TEXT NOT NULL,
                account_id TEXT NOT NULL DEFAULT '',
                phone TEXT NOT NULL DEFAULT '',
                FOREIGN KEY (tenant_id) REFERENCES tenants(tenant_id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS sos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tenant_id TEXT NOT NULL,                 -- the home
                by_name TEXT NOT NULL,
                state TEXT NOT NULL DEFAULT 'active',    -- active | answered | cancelled | unanswered
                step INTEGER NOT NULL DEFAULT 0,         -- alerts sent so far
                next_at INTEGER NOT NULL,
                answered_by TEXT NOT NULL DEFAULT '',
                at INTEGER NOT NULL,
                FOREIGN KEY (tenant_id) REFERENCES tenants(tenant_id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS events (          -- Harikson Calendar, see events.py
                id TEXT PRIMARY KEY,
                tenant_id TEXT NOT NULL,                 -- the person's own account
                title TEXT NOT NULL,
                place TEXT NOT NULL DEFAULT '',
                "at" INTEGER NOT NULL,
                "end" INTEGER NOT NULL,
                all_day INTEGER NOT NULL DEFAULT 0,
                "repeat" TEXT NOT NULL DEFAULT '',       -- '' | week | month | year
                remind INTEGER,                          -- minutes before, NULL = no reminder
                shared INTEGER NOT NULL DEFAULT 0,       -- everyone in the home sees it
                device_id TEXT NOT NULL DEFAULT '',      -- the robot that says it, '' = phone only
                next_ring INTEGER NOT NULL DEFAULT 0,
                FOREIGN KEY (tenant_id) REFERENCES tenants(tenant_id) ON DELETE CASCADE
            );
            CREATE INDEX IF NOT EXISTS idx_events_tenant ON events(tenant_id);
            CREATE INDEX IF NOT EXISTS idx_events_ring ON events(next_ring);
            CREATE TABLE IF NOT EXISTS swiggy_links (
                tenant_id TEXT PRIMARY KEY,
                token TEXT NOT NULL,                     -- encrypted, see swiggy.py
                address_id TEXT NOT NULL DEFAULT '',     -- Swiggy's id; the address itself is not kept
                address TEXT NOT NULL DEFAULT '',        -- its short name, e.g. Home
                day_limit INTEGER NOT NULL DEFAULT 1000, -- rupees
                spent_on TEXT NOT NULL DEFAULT '',
                spent REAL NOT NULL DEFAULT 0,
                FOREIGN KEY (tenant_id) REFERENCES tenants(tenant_id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS google_links (
                tenant_id TEXT PRIMARY KEY,
                token TEXT NOT NULL,                     -- encrypted with the server's secret (gcal.py)
                speak INTEGER NOT NULL DEFAULT 0,        -- the robot may read it to whoever asks
                at INTEGER NOT NULL,
                FOREIGN KEY (tenant_id) REFERENCES tenants(tenant_id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS phones (          -- a person's own number, proven with an SMS code
                phone TEXT PRIMARY KEY,                  -- 919876543210
                tenant_id TEXT NOT NULL UNIQUE,
                findable INTEGER NOT NULL DEFAULT 1,
                FOREIGN KEY (tenant_id) REFERENCES tenants(tenant_id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS signup_codes (
                email TEXT PRIMARY KEY,
                code_hash TEXT NOT NULL,
                fails INTEGER NOT NULL DEFAULT 0,
                expires INTEGER NOT NULL,
                created_at INTEGER NOT NULL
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
        added = {
            "device_inventory": [("lost", "INTEGER NOT NULL DEFAULT 0"), ("activated_at", "INTEGER NOT NULL DEFAULT 0"),
                                 ("warranty_until", "INTEGER NOT NULL DEFAULT 0"), ("model", "TEXT NOT NULL DEFAULT 'harikson'")],
            "devices": [("diag_until", "INTEGER NOT NULL DEFAULT 0"), ("room", "TEXT NOT NULL DEFAULT ''"),
                        ("shared", "INTEGER NOT NULL DEFAULT 1"),  # people outside the home may see and call it
                        ("wake", "TEXT NOT NULL DEFAULT ''")],  # its own wake name, once one passed the name check
            "smart_devices": [("off_at", "INTEGER NOT NULL DEFAULT 0"),  # when its timer switches it off
                              ("daily_at", "TEXT NOT NULL DEFAULT ''"), ("daily_min", "INTEGER NOT NULL DEFAULT 0"),  # on every day at, for minutes
                              ("daily_done", "TEXT NOT NULL DEFAULT ''")],
            "profiles": [("account_id", "TEXT NOT NULL DEFAULT ''"), ("can_settings", "INTEGER NOT NULL DEFAULT 0")],
            "alarms": [("days", "TEXT NOT NULL DEFAULT ''"),        # '135' = Mon, Wed, Fri
                       ("for_account", "TEXT NOT NULL DEFAULT ''"),  # rings on this person's phone too
                       ("due_at", "INTEGER NOT NULL DEFAULT 0"), ("asks", "INTEGER NOT NULL DEFAULT 0"),  # medicine not taken yet
                       ("taken_at", "INTEGER NOT NULL DEFAULT 0"), ("tell", "INTEGER NOT NULL DEFAULT 1")],
            "firmware_releases": [("rollout", "INTEGER NOT NULL DEFAULT 100"), ("paused", "INTEGER NOT NULL DEFAULT 0")],
            "vault_items": [("removed", "INTEGER NOT NULL DEFAULT 0")],  # by support: members cannot restore it
            "calls": [("peer_id", "TEXT NOT NULL DEFAULT ''")],  # so "call back" reaches the same person
            "circles": [("suspended", "INTEGER NOT NULL DEFAULT 0")],
            "polls": [("reunion_json", "TEXT NOT NULL DEFAULT ''")],  # {place, dates, fixed, time} when it plans a reunion
            "memories": [("approved", "INTEGER NOT NULL DEFAULT 1"), ("profile_id", "INTEGER NOT NULL DEFAULT 0"),
                         ("kind", "TEXT NOT NULL DEFAULT ''"), ("learned", "INTEGER NOT NULL DEFAULT 0")],  # learned: noticed by itself
            "conversations": [("profile_id", "INTEGER NOT NULL DEFAULT 0")],
            "messages": [("deliver_at", "INTEGER NOT NULL DEFAULT 0"), ("audio", "TEXT NOT NULL DEFAULT ''"),
                         ("summary", "TEXT NOT NULL DEFAULT ''"), ("urgent", "INTEGER NOT NULL DEFAULT 0"),
                         ("pushed", "INTEGER NOT NULL DEFAULT 1")],  # old messages never buzz; add_message writes 0
            "contact_names": [("phone", "TEXT NOT NULL DEFAULT ''")],
            "tenants": [("people_code", "TEXT NOT NULL DEFAULT ''"),  # what others scan or type to ask to connect
                        ("quiet_start", "TEXT NOT NULL DEFAULT ''"), ("quiet_end", "TEXT NOT NULL DEFAULT ''"),
                        ("facts_scanned_at", "INTEGER NOT NULL DEFAULT 0"),
                        ("learn", "TEXT NOT NULL DEFAULT 'ask'"),  # ask | auto | off: noticing things about this person
                        ("plan", "TEXT NOT NULL DEFAULT 'free'"), ("plan_until", "INTEGER NOT NULL DEFAULT 0"),
                        ("phone", "TEXT NOT NULL DEFAULT ''"), ("billing_state", "TEXT NOT NULL DEFAULT ''"),
                        ("away", "INTEGER NOT NULL DEFAULT 0"), ("away_note", "TEXT NOT NULL DEFAULT ''"),
                        ("call_mode", "TEXT NOT NULL DEFAULT 'receptionist'"),
                        ("suspended", "INTEGER NOT NULL DEFAULT 0"),  # from circles and messages, not from their own robot
                        ("goals_private", "INTEGER NOT NULL DEFAULT 1")],
        }
        for table, columns in added.items():
            have = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
            for col, decl in columns:
                if col not in have:
                    conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {decl}")
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_profiles_account ON profiles(account_id) WHERE account_id != ''")
        # Two products may both have a 1.0.0: releases are per model
        if "model" not in {r["name"] for r in conn.execute("PRAGMA table_info(firmware_releases)")}:
            conn.execute("CREATE TABLE firmware_new (model TEXT NOT NULL DEFAULT 'harikson', version TEXT NOT NULL, sha256 TEXT NOT NULL, "
                         "size INTEGER NOT NULL, created_at INTEGER NOT NULL, rollout INTEGER NOT NULL DEFAULT 100, "
                         "paused INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (model, version))")
            conn.execute("INSERT INTO firmware_new (version, sha256, size, created_at, rollout, paused) "
                         "SELECT version, sha256, size, created_at, rollout, paused FROM firmware_releases")
            conn.execute("DROP TABLE firmware_releases")
            conn.execute("ALTER TABLE firmware_new RENAME TO firmware_releases")
        conn.execute("INSERT OR IGNORE INTO products (model, name, kind, caps_json, default_name, created_at) VALUES (?, ?, 'robot', ?, 'Harikson', ?)",
                     ("harikson", "Harikson robot", json.dumps(["talk", "alarms", "calls", "wave", "volume", "mic", "wake_name"]), int(time.time())))
        # Pretend devices that every new account used to get
        conn.execute("DELETE FROM smart_devices WHERE (name = 'Bedroom Light' AND protocol = 'zigbee2mqtt') OR (name = 'Ceiling Fan' AND protocol = 'esp_now')")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_messages_push ON messages(deliver_at) WHERE pushed = 0")
        # Robots paired before activation was recorded
        conn.execute("UPDATE device_inventory SET activated_at = COALESCE((SELECT MIN(at) FROM device_events e WHERE e.device_id = "
                     "device_inventory.device_id AND event = 'paired'), created_at) "
                     "WHERE activated_at = 0 AND device_id IN (SELECT device_id FROM devices)")
        conn.execute("UPDATE device_inventory SET warranty_until = activated_at + ? WHERE activated_at > 0 AND warranty_until = 0", (WARRANTY,))
        # Replaced by circles / messages (Dec 2026)
        conn.execute("DROP TABLE IF EXISTS circle")
        conn.execute("DROP TABLE IF EXISTS robot_messages")


def create_tenant(email: str, password: str, owner_name: str = "Ajay", home_city: str = "Delhi") -> dict:
    tenant_id = "ten_" + secrets.token_hex(6)
    now = int(time.time())
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO tenants (tenant_id, email, password_hash, owner_name, home_city, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (tenant_id, email.lower().strip(), _hash_password(password), owner_name.strip() or "Ajay", home_city.strip() or "Delhi", now),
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


def add_inventory(device_id: str, model: str = "harikson") -> str:
    """Factory step: record a robot and return its factory secret (shown once)."""
    secret = secrets.token_urlsafe(32)
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO device_inventory (device_id, factory_secret_hash, created_at, model) VALUES (?, ?, ?, ?)",
            (device_id, _sha(secret), int(time.time()), model),
        )
        log_event(conn, device_id, "made")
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
        log_event(conn, device_id, "factory reset" if reset else "registered")
        if reset:
            for table, col in (("alarms", "device_id"), ("routines", "device_id"), ("mesh_nodes", "gateway_device_id"), ("devices", "device_id")):
                conn.execute(f"DELETE FROM {table} WHERE {col} = ?", (device_id,))
            conn.execute("DELETE FROM smart_devices WHERE id = ? AND protocol = 'wifi'", (device_id,))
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
            conn.execute("UPDATE devices SET tenant_id = ?, name = ?, diag_until = 0, room = '', wake = '' WHERE device_id = ?", (tenant_id, name, device_id))
        else:
            conn.execute(
                "INSERT INTO devices (device_id, tenant_id, name, device_token) VALUES (?, ?, ?, '')",
                (device_id, tenant_id, name),
            )
        conn.execute("UPDATE device_inventory SET activated_at = ?, warranty_until = ? WHERE device_id = ? AND activated_at = 0",
                     (now, now + WARRANTY, device_id))
        log_event(conn, device_id, "paired")
        return dict(conn.execute("SELECT * FROM devices WHERE device_id = ?", (device_id,)).fetchone())


RELEASES_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "releases")


def version_key(v: str) -> tuple:
    """'0.10.2' -> (0, 10, 2) so versions compare as numbers, not text."""
    try:
        return tuple(int(x) for x in v.strip().lstrip("v").split("."))
    except ValueError:
        return ()


def add_release(version: str, sha256: str, size: int, model: str = "harikson") -> None:
    with get_conn() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO firmware_releases (version, sha256, size, created_at, model) VALUES (?, ?, ?, ?, ?)",
            (version, sha256, size, int(time.time()), model),
        )


def device_model(device_id: str) -> str:
    with get_conn() as conn:
        r = conn.execute("SELECT model FROM device_inventory WHERE device_id = ?", (device_id,)).fetchone()
    return r["model"] if r else "harikson"


def release_file(version: str, model: str = "harikson") -> str:
    return os.path.join(RELEASES_DIR, f"{version}.bin" if model == "harikson" else f"{model}-{version}.bin")


def latest_release(model: str = "harikson") -> dict | None:
    with get_conn() as conn:
        rows = [dict(r) for r in conn.execute("SELECT * FROM firmware_releases WHERE model = ?", (model,))]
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
        if cur.rowcount == 1:
            log_event(conn, device_id, "lost" if lost else "found", "by owner")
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
            "SELECT d.*, COALESCE(i.lost, 0) AS lost, COALESCE(i.warranty_until, 0) AS warranty_until, "
            "COALESCE(i.model, 'harikson') AS model "
            "FROM devices d LEFT JOIN device_inventory i USING (device_id) "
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
            old = conn.execute("SELECT fw_version FROM devices WHERE device_id = ?", (device_id,)).fetchone()
            if old and old["fw_version"] != fw:
                log_event(conn, device_id, "firmware", f"{old['fw_version']} -> {fw}")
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


def add_conversation(tenant_id: str, device_id: str, user_text: str, reply_text: str, intent: str = "chat", profile_id: int = 0) -> None:
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO conversations (tenant_id, device_id, user_text, reply_text, intent, created_at, profile_id) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (tenant_id, device_id, user_text, reply_text, intent, int(time.time()), profile_id),
        )


# What the account owner may see in the portal: everything except other adults' private things
NOT_PRIVATE = " AND profile_id NOT IN (SELECT id FROM profiles WHERE role = 'adult')"


def get_recent_conversations(tenant_id: str, limit: int = 10, profile_id: int | None = None) -> list[dict]:
    """One profile's chat (0 = household), or None for the portal view."""
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM conversations WHERE tenant_id = ?"
            + (NOT_PRIVATE if profile_id is None else " AND profile_id = ?") + " ORDER BY id DESC LIMIT ?",
            (tenant_id, limit) if profile_id is None else (tenant_id, profile_id, limit),
        ).fetchall()
        return [dict(r) for r in reversed(rows)]


def clear_conversations(tenant_id: str, profile_id: int | None = None) -> None:
    """One person's chat, or (None) all that the owner may see."""
    with get_conn() as conn:
        conn.execute("DELETE FROM conversations WHERE tenant_id = ?" + (NOT_PRIVATE if profile_id is None else " AND profile_id = ?"),
                     (tenant_id,) if profile_id is None else (tenant_id, profile_id))


def create_alarm(tenant_id: str, device_id: str, kind: str, label: str, trigger_at: int, repeat_daily: bool = False,
                 days: str = "", for_account: str = "", tell: bool = True) -> dict:
    aid = "alm_" + secrets.token_hex(5)
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO alarms (id, tenant_id, device_id, kind, label, trigger_at, repeat_daily, days, for_account, tell) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (aid, tenant_id, device_id, kind, label, trigger_at, 1 if repeat_daily else 0, days, for_account, int(tell)),
        )
        return dict(conn.execute("SELECT * FROM alarms WHERE id = ?", (aid,)).fetchone())


def next_ring(alarm: dict, now: int) -> int:
    """When a repeating alarm rings next, or 0 when it was a single one. India has no clock change, so a day is 86400 s."""
    if not alarm["repeat_daily"] and not alarm["days"]:
        return 0
    at = alarm["trigger_at"]
    while at <= now or (alarm["days"] and str(time.gmtime(at + 19800).tm_wday + 1) not in alarm["days"]):
        at += 86400
    return at


def medicine_taken(tenant_id: str, alarm_id: str = "") -> int:
    """One medicine, or (by voice) every one that is being asked about now."""
    with get_conn() as conn:
        return conn.execute("UPDATE alarms SET due_at = 0, asks = 0, taken_at = ? WHERE tenant_id = ? AND kind = 'medicine' AND "
                            + ("id = ?" if alarm_id else "due_at > 0"),
                            (int(time.time()), tenant_id, *([alarm_id] if alarm_id else []))).rowcount


def list_alarms(tenant_id: str) -> list[dict]:
    with get_conn() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM alarms WHERE tenant_id = ? ORDER BY trigger_at ASC", (tenant_id,)).fetchall()]


def delete_alarm(tenant_id: str, alarm_id: str) -> str | None:
    """Returns the robot the alarm was on (to resend its list), None if not found."""
    with get_conn() as conn:
        row = conn.execute("SELECT device_id FROM alarms WHERE id = ? AND tenant_id = ?", (alarm_id, tenant_id)).fetchone()
        conn.execute("DELETE FROM alarms WHERE id = ? AND tenant_id = ?", (alarm_id, tenant_id))
        return row["device_id"] if row else None


ROBOT_ALARM_MAX = 20  # what the robot keeps in NVS: always the next ones, sent again whenever something changes
ALARMS_MAX = 200      # in one home
EVENTS_MAX = 1000     # in one person's calendar


def alarms_full(tenant_id: str) -> bool:
    with get_conn() as conn:
        return conn.execute("SELECT COUNT(*) FROM alarms WHERE tenant_id = ? AND enabled = 1 AND fired = 0", (tenant_id,)).fetchone()[0] >= ALARMS_MAX


def robot_alarms(device_id: str) -> list[dict]:
    """The next alarms and event reminders. The robot saves them, so it can ring them without internet.
    Events only while the robot is still in the home of the person whose event it is."""
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT id, kind, label, trigger_at, repeat_daily FROM alarms WHERE device_id = ? AND enabled = 1 AND fired = 0 "
            "UNION ALL SELECT e.id, 'reminder', e.title, e.next_ring, 0 FROM events e JOIN devices d ON d.device_id = e.device_id "
            "WHERE e.device_id = ? AND e.next_ring > 0 AND "
            "d.tenant_id = COALESCE((SELECT p.tenant_id FROM profiles p WHERE p.account_id = e.tenant_id), e.tenant_id) "
            "ORDER BY 4 LIMIT ?",
            (device_id, device_id, ROBOT_ALARM_MAX),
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


def smart_device(tenant_id: str, smart_id: str) -> dict | None:
    return next((s for s in list_smart_devices(tenant_id) if s["id"] == smart_id), None)


def set_smart(smart_id: str, **fields) -> None:
    f = {k: v for k, v in fields.items() if k in ("name", "room", "state_on", "off_at", "daily_at", "daily_min", "daily_done") and v is not None}
    if f:
        with get_conn() as conn:
            conn.execute(f"UPDATE smart_devices SET {', '.join(k + ' = ?' for k in f)} WHERE id = ?", (*f.values(), smart_id))


def pair_smart(tenant_id: str, device_id: str, name: str, kind: str) -> dict | None:
    """A plug, light or pump whose button was just held. None = lost, or it still belongs to another home."""
    now = int(time.time())
    with get_conn() as conn:
        inv = conn.execute("SELECT lost FROM device_inventory WHERE device_id = ?", (device_id,)).fetchone()
        old = conn.execute("SELECT tenant_id FROM smart_devices WHERE id = ?", (device_id,)).fetchone()
        if not inv or inv["lost"] or (old and old["tenant_id"] != tenant_id):
            return None
        conn.execute("INSERT OR IGNORE INTO smart_devices (id, tenant_id, name, room, kind, protocol) VALUES (?, ?, ?, '', ?, 'wifi')",
                     (device_id, tenant_id, name, kind))
        conn.execute("UPDATE device_inventory SET activated_at = ?, warranty_until = ? WHERE device_id = ? AND activated_at = 0",
                     (now, now + WARRANTY, device_id))
        log_event(conn, device_id, "paired")
    return smart_device(tenant_id, device_id)


def smart_owner(device_id: str) -> str:
    with get_conn() as conn:
        r = conn.execute("SELECT tenant_id FROM smart_devices WHERE id = ?", (device_id,)).fetchone()
    return r["tenant_id"] if r else ""


def delete_smart(tenant_id: str, smart_id: str) -> bool:
    with get_conn() as conn:
        return conn.execute("DELETE FROM smart_devices WHERE id = ? AND tenant_id = ?", (smart_id, tenant_id)).rowcount == 1


def smart_due(hhmm: str, today: str) -> list[dict]:
    with get_conn() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM smart_devices WHERE daily_at = ? AND daily_done != ?", (hhmm, today))]


# ---------- Google Calendar, mobile number ----------
def google_link(tenant_id: str) -> dict | None:
    with get_conn() as conn:
        r = conn.execute("SELECT * FROM google_links WHERE tenant_id = ?", (tenant_id,)).fetchone()
    return dict(r) if r else None


def save_google(tenant_id: str, token: str) -> None:
    with get_conn() as conn:
        conn.execute("INSERT INTO google_links (tenant_id, token, at) VALUES (?, ?, ?) ON CONFLICT(tenant_id) DO UPDATE SET token = excluded.token, at = excluded.at",
                     (tenant_id, token, int(time.time())))


def google_speak(tenant_id: str, on: bool) -> None:
    with get_conn() as conn:
        conn.execute("UPDATE google_links SET speak = ? WHERE tenant_id = ?", (int(on), tenant_id))


def delete_google(tenant_id: str) -> None:
    with get_conn() as conn:
        conn.execute("DELETE FROM google_links WHERE tenant_id = ?", (tenant_id,))


def swiggy_link(tenant_id: str) -> dict | None:
    with get_conn() as conn:
        r = conn.execute("SELECT * FROM swiggy_links WHERE tenant_id = ?", (tenant_id,)).fetchone()
    return dict(r) if r else None


def save_swiggy(tenant_id: str, token: str) -> None:
    with get_conn() as conn:
        conn.execute("INSERT INTO swiggy_links (tenant_id, token) VALUES (?, ?) ON CONFLICT(tenant_id) DO UPDATE SET token = excluded.token", (tenant_id, token))


def set_swiggy(tenant_id: str, **new) -> None:
    assert set(new) <= {"address_id", "address", "day_limit"}
    with get_conn() as conn:
        conn.execute(f"UPDATE swiggy_links SET {', '.join(k + ' = ?' for k in new)} WHERE tenant_id = ?", (*new.values(), tenant_id))


def add_swiggy_spent(tenant_id: str, day: str, amount: float) -> None:
    with get_conn() as conn:
        conn.execute("UPDATE swiggy_links SET spent = CASE WHEN spent_on = ? THEN spent ELSE 0 END + ?, spent_on = ? WHERE tenant_id = ?", (day, amount, day, tenant_id))


def delete_swiggy(tenant_id: str) -> None:
    with get_conn() as conn:
        conn.execute("DELETE FROM swiggy_links WHERE tenant_id = ?", (tenant_id,))


def my_phone(tenant_id: str) -> dict | None:
    with get_conn() as conn:
        r = conn.execute("SELECT phone, findable FROM phones WHERE tenant_id = ?", (tenant_id,)).fetchone()
    return dict(r) if r else None


def save_phone(tenant_id: str, phone: str) -> None:
    """Whoever proves the number last has it: numbers get new owners."""
    with get_conn() as conn:
        conn.execute("DELETE FROM phones WHERE phone = ? OR tenant_id = ?", (phone, tenant_id))
        conn.execute("INSERT INTO phones (phone, tenant_id) VALUES (?, ?)", (phone, tenant_id))


def phone_findable(tenant_id: str, on: bool) -> None:
    with get_conn() as conn:
        conn.execute("UPDATE phones SET findable = ? WHERE tenant_id = ?", (int(on), tenant_id))


def delete_phone(tenant_id: str) -> None:
    with get_conn() as conn:
        conn.execute("DELETE FROM phones WHERE tenant_id = ?", (tenant_id,))


def tenant_by_phone(phone: str) -> dict | None:
    with get_conn() as conn:
        r = conn.execute("SELECT tenant_id FROM phones WHERE phone = ? AND findable = 1", (phone,)).fetchone()
    return get_tenant_by_id(r["tenant_id"]) if r else None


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
            "SELECT t.tenant_id, t.email, t.owner_name, t.home_city, t.created_at, t.suspended, "
            "(SELECT COUNT(*) FROM devices d WHERE d.tenant_id = t.tenant_id) AS robots, "
            "(SELECT MAX(created_at) FROM conversations c WHERE c.tenant_id = t.tenant_id) AS last_active "
            "FROM tenants t ORDER BY t.created_at DESC LIMIT ?", (limit,)
        ).fetchall()
    return [dict(r) for r in rows]


def admin_robots(limit: int = 1000) -> list[dict]:
    """Every robot: factory-made ones (inventory) and dev robots that only exist as paired devices."""
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT i.device_id, i.model, i.lost, i.created_at AS made_at, (i.token_hash != '') AS registered, i.activated_at, i.warranty_until, "
            "d.name, d.fw_version, d.online, d.last_seen, d.diag_until, t.email AS owner "
            "FROM device_inventory i LEFT JOIN devices d ON d.device_id = i.device_id "
            "LEFT JOIN tenants t ON t.tenant_id = d.tenant_id "
            "UNION ALL "
            "SELECT d.device_id, 'harikson', 0, NULL, 1, 0, 0, d.name, d.fw_version, d.online, d.last_seen, d.diag_until, t.email "
            "FROM devices d LEFT JOIN tenants t ON t.tenant_id = d.tenant_id "
            "WHERE d.device_id NOT IN (SELECT device_id FROM device_inventory) "
            "ORDER BY device_id LIMIT ?", (limit,)
        ).fetchall()
    return [dict(r) for r in rows]


def admin_set_lost(device_id: str, lost: bool) -> bool:
    """Support: block or unblock any factory-registered robot."""
    with get_conn() as conn:
        ok = conn.execute("UPDATE device_inventory SET lost = ?, pair_code = '' WHERE device_id = ?",
                          (int(lost), device_id)).rowcount == 1
        if ok:
            log_event(conn, device_id, "lost" if lost else "found", "by support")
        return ok


def list_releases() -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute("SELECT model, version, sha256, size, created_at, rollout, paused, "
                            "(SELECT COUNT(*) FROM devices d WHERE d.fw_version = r.version AND "
                            "COALESCE((SELECT model FROM device_inventory i WHERE i.device_id = d.device_id), 'harikson') = r.model) AS running, "
                            + ", ".join(f"(SELECT COUNT(*) FROM ota_status o WHERE o.version = r.version AND state = '{s}' AND "
                                        "COALESCE((SELECT model FROM device_inventory i WHERE i.device_id = o.device_id), 'harikson') = r.model) AS " + s
                                        for s in ("offered", "downloading", "updated", "failed"))
                            + " FROM firmware_releases r").fetchall()
    return sorted((dict(r) for r in rows), key=lambda r: version_key(r["version"]), reverse=True)


APP_SLOT_BYTES = 0x600000  # partitions.csv app0/app1


def publish_release(data: bytes, version: str, rollout: int = 100, model: str = "harikson") -> dict:
    """Check and store an OTA build. Raises ValueError with the reason."""
    version = version.strip()
    if not version_key(version):
        raise ValueError(f"bad version {version!r}, use numbers like 0.2.0")
    if not data or data[0] != 0xE9:
        raise ValueError("not an ESP32 app image (first byte must be 0xE9): use the app .bin, not the merged one")
    if len(data) > APP_SLOT_BYTES:
        raise ValueError("image bigger than the 6 MB app slot")
    latest = latest_release(model)
    if latest and version_key(version) <= version_key(latest["version"]):
        raise ValueError(f"version must be higher than {latest['version']}")
    os.makedirs(RELEASES_DIR, exist_ok=True)
    tmp = os.path.join(RELEASES_DIR, f".{version}.bin.tmp")
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, release_file(version, model))
    sha = hashlib.sha256(data).hexdigest()
    add_release(version, sha, len(data), model)
    set_release(version, rollout, model=model)
    return {"model": model, "version": version, "sha256": sha, "size": len(data)}


# ---------- Personal memory (facts the owner asked the robot to remember) ----------
MEMORY_MAX = 50


def list_memories(tenant_id: str, approved_only: bool = True, profile_id: int = 0) -> list[dict]:
    """What a speaker may use: household memories plus that profile's own."""
    with get_conn() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT id, text, approved, created_at, profile_id, kind, learned FROM memories WHERE tenant_id = ? AND profile_id IN (0, ?) "
            + ("AND approved = 1 " if approved_only else "") + "ORDER BY id", (tenant_id, profile_id))]


def portal_memories(tenant_id: str) -> list[dict]:
    with get_conn() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT id, text, approved, created_at, profile_id, kind, learned FROM memories WHERE tenant_id = ?" + NOT_PRIVATE + " ORDER BY id", (tenant_id,))]


def _same(text: str) -> str:
    """Two texts with the same fingerprint say the same. The hour of a habit does not count."""
    return hashlib.sha256(text.split("\u201d around")[0].strip(" .").lower().encode()).hexdigest()


def _not_again(conn, tenant_id: str, where: str, args: tuple) -> None:
    """Remember that these noticed things were not wanted."""
    for r in conn.execute("SELECT profile_id, text FROM memories WHERE tenant_id = ? AND learned = 1 AND " + where, (tenant_id, *args)).fetchall():
        conn.execute("INSERT OR IGNORE INTO memory_no VALUES (?, ?, ?)", (tenant_id, r["profile_id"], _same(r["text"])))


def add_memory(tenant_id: str, text: str, approved: bool = True, profile_id: int = 0, kind: str = "", learned: bool = False) -> dict | None:
    """None when full (suggestions count too) or already known. The limit is per person.
    learned: noticed by itself. Then also None if they did not want it before, or if it would leave little room for what they ask for."""
    with get_conn() as conn:
        if learned:
            have = [_same(r["text"]) for r in conn.execute("SELECT text FROM memories WHERE tenant_id = ? AND profile_id IN (0, ?)", (tenant_id, profile_id))]
            if _same(text) in have or conn.execute("SELECT 1 FROM memory_no WHERE tenant_id = ? AND profile_id = ? AND hash = ?", (tenant_id, profile_id, _same(text))).fetchone() \
                    or conn.execute("SELECT COUNT(*) FROM memories WHERE tenant_id = ? AND profile_id = ?", (tenant_id, profile_id)).fetchone()[0] >= MEMORY_MAX * 0.6:
                return None
        if conn.execute("SELECT 1 FROM memories WHERE tenant_id = ? AND profile_id = ? AND lower(text) = lower(?)",
                        (tenant_id, profile_id, text)).fetchone():
            return None
        if conn.execute("SELECT COUNT(*) FROM memories WHERE tenant_id = ? AND profile_id = ?",
                        (tenant_id, profile_id)).fetchone()[0] >= MEMORY_MAX:
            return None
        cur = conn.execute("INSERT INTO memories (tenant_id, text, approved, created_at, profile_id, kind, learned) VALUES (?, ?, ?, ?, ?, ?, ?)",
                           (tenant_id, text, int(approved), int(time.time()), profile_id, kind, int(learned)))
        return {"id": cur.lastrowid, "text": text, "approved": int(approved)}


def update_memory(tenant_id: str, memory_id: int, text: str | None = None, approved: bool | None = None,
                  profile_id: int | None = None) -> bool:
    """From the portal: never another adult's private memory. profile_id: only that member's own."""
    with get_conn() as conn:
        if not conn.execute("SELECT 1 FROM memories WHERE id = ? AND tenant_id = ?" + (NOT_PRIVATE if profile_id is None else " AND profile_id = ?"),
                            (memory_id, tenant_id) if profile_id is None else (memory_id, tenant_id, profile_id)).fetchone():
            return False
        if text is not None:
            _not_again(conn, tenant_id, "id = ? AND text != ?", (memory_id, text))  # the old words were wrong
            conn.execute("UPDATE memories SET text = ? WHERE id = ?", (text, memory_id))
        if approved is not None:
            conn.execute("UPDATE memories SET approved = ? WHERE id = ?", (int(approved), memory_id))
        return True


def search_conversations(tenant_id: str, words: list[str], limit: int = 3, profile_id: int = 0) -> list[dict]:
    """Newest turns containing all the words."""
    if not words:
        return []
    q = "SELECT user_text, reply_text, created_at FROM conversations WHERE tenant_id = ? AND profile_id = ?"
    args: list = [tenant_id, profile_id]
    for w in words[:5]:
        q += " AND (user_text LIKE ? OR reply_text LIKE ?)"
        args += [f"%{w}%", f"%{w}%"]
    with get_conn() as conn:
        return [dict(r) for r in conn.execute(q + " ORDER BY id DESC LIMIT ?", (*args, limit))]


def tenants_to_scan(limit: int = 20) -> list[dict]:
    """Homes with conversations newer than their last fact scan, at most once a day each."""
    with get_conn() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT t.tenant_id, t.owner_name, t.facts_scanned_at FROM tenants t WHERE EXISTS "
            "(SELECT 1 FROM conversations c WHERE c.tenant_id = t.tenant_id AND c.created_at > t.facts_scanned_at) "
            "AND t.facts_scanned_at < ? ORDER BY t.facts_scanned_at LIMIT ?", (int(time.time()) - 20 * 3600, limit))]


def set_learn(account_id: str, mode: str) -> None:
    with get_conn() as conn:
        conn.execute("UPDATE tenants SET learn = ? WHERE tenant_id = ?", (mode, account_id))


def learners(tenant_id: str) -> list[dict]:
    """Whose chats in this home may be learned from: the owner's (0 = said to the robot, -1 = in the app) and each adult's who has
    the app, so that they can see it and say no. Never a child's."""
    with get_conn() as conn:
        me = conn.execute("SELECT learn FROM tenants WHERE tenant_id = ?", (tenant_id,)).fetchone()
        rows = conn.execute("SELECT p.id, p.role, p.account_id, t.learn FROM profiles p LEFT JOIN tenants t ON t.tenant_id = p.account_id WHERE p.tenant_id = ?", (tenant_id,)).fetchall()
    if not me:
        return []
    own = [{"pid": pid, "account": tenant_id, "mode": me["learn"]} for pid in (0, -1, *(r["id"] for r in rows if r["role"] == "owner"))]
    return [x for x in own + [{"pid": r["id"], "account": r["account_id"], "mode": r["learn"]} for r in rows if r["role"] == "adult" and r["account_id"] and r["learn"]] if x["mode"] != "off"]


def conversations_since(tenant_id: str, since: int, limit: int = 80, profile_id: int = 0) -> list[dict]:
    with get_conn() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT user_text, reply_text, created_at FROM conversations WHERE tenant_id = ? AND created_at > ? "
            "AND profile_id = ? AND intent IN ('chat', 'app') ORDER BY id DESC LIMIT ?", (tenant_id, since, profile_id, limit))]


def mark_facts_scanned(tenant_id: str, at: int) -> None:
    with get_conn() as conn:
        conn.execute("UPDATE tenants SET facts_scanned_at = ? WHERE tenant_id = ?", (at, tenant_id))


def forget_learned(tenant_id: str, profile_ids: list[int]) -> int:
    """Everything it noticed by itself about one person."""
    where = f"profile_id IN ({', '.join('?' * len(profile_ids))})"
    with get_conn() as conn:
        _not_again(conn, tenant_id, where, tuple(profile_ids))
        return conn.execute("DELETE FROM memories WHERE tenant_id = ? AND learned = 1 AND " + where, (tenant_id, *profile_ids)).rowcount


def delete_memory(tenant_id: str, memory_id: int, profile_id: int | None = None, household: bool = True) -> bool:
    """By voice: the speaker's own (profile_id), and household ones if allowed; from the portal (None): not another adult's."""
    with get_conn() as conn:
        _not_again(conn, tenant_id, "id = ?" + (NOT_PRIVATE if profile_id is None else " AND profile_id IN (?, ?)"),
                   (memory_id,) if profile_id is None else (memory_id, profile_id, 0 if household else profile_id))
        if profile_id is None:
            return conn.execute("DELETE FROM memories WHERE id = ? AND tenant_id = ?" + NOT_PRIVATE, (memory_id, tenant_id)).rowcount == 1
        return conn.execute("DELETE FROM memories WHERE id = ? AND tenant_id = ? AND profile_id IN (?, ?)",
                            (memory_id, tenant_id, profile_id, 0 if household else profile_id)).rowcount == 1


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
        conn.execute("DELETE FROM push_subs WHERE tenant_id = ?", (tenant_id,))  # a lost phone stops getting messages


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
    for c in my_circles(tenant_id):
        leave_circle(c["id"], tenant_id)  # hands ownership on, so no circle is left without an owner
    home = membership(tenant_id)
    if home:
        delete_profile(home["tenant_id"], home["id"])
    with get_conn() as conn:
        conn.execute("DELETE FROM emergency_contacts WHERE account_id = ?", (tenant_id,))
        dids = [r["device_id"] for r in conn.execute("SELECT device_id FROM devices WHERE tenant_id = ?", (tenant_id,))]
        for d in dids:
            log_event(conn, d, "unpaired", "account deleted")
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
                                  "WHERE tenant_id = ?" + NOT_PRIVATE + " ORDER BY id", tenant_id),
            "alarms": rows("SELECT device_id, kind, label, trigger_at, repeat_daily, enabled, fired FROM alarms WHERE tenant_id = ?", tenant_id),
            "calendar": rows('SELECT title, place, "at", "end", all_day, "repeat", remind, shared FROM events WHERE tenant_id = ?', tenant_id),
            "routines": rows("SELECT * FROM routines WHERE tenant_id = ?", tenant_id),
            "calls": rows("SELECT peer, direction, result, started_at, seconds FROM calls WHERE tenant_id = ? ORDER BY id", tenant_id),
            "lists": rows("SELECT list_name, text, created_at FROM list_items WHERE tenant_id = ?", tenant_id),
            "memories": rows("SELECT text, kind, learned, approved, created_at FROM memories WHERE tenant_id = ?" + NOT_PRIVATE, tenant_id),
            "goals": rows("SELECT day, text, status FROM goals WHERE tenant_id = ? ORDER BY id", tenant_id),
            "emergency_contacts": rows("SELECT name, phone FROM emergency_contacts WHERE tenant_id = ?", tenant_id),
            "notifications": rows("SELECT title, body, at FROM notifications WHERE tenant_id = ? ORDER BY id", tenant_id),
            "family": rows("SELECT name, role, created_at FROM profiles WHERE tenant_id = ?", tenant_id),
            "payments": rows("SELECT order_id, plan_name, amount, status, invoice_no, created_at, paid_at FROM payments "
                             "WHERE tenant_id = ?", tenant_id),
            "smart_devices": rows("SELECT * FROM smart_devices WHERE tenant_id = ?", tenant_id),
            "mesh_nodes": rows("SELECT * FROM mesh_nodes WHERE tenant_id = ?", tenant_id),
            "saved_names": rows("SELECT name, phone FROM contact_names WHERE tenant_id = ?", tenant_id),
            "mobile_number": rows("SELECT phone, findable FROM phones WHERE tenant_id = ?", tenant_id),
            "swiggy": rows("SELECT address, day_limit, spent_on, spent FROM swiggy_links WHERE tenant_id = ?", tenant_id),  # never the key
            "google_calendar": rows("SELECT speak, at FROM google_links WHERE tenant_id = ?", tenant_id),  # never the key
            "people": [{"name": x["name"], "accepted": bool(x["accepted"])} for x in links(tenant_id)],
            "circles": rows("SELECT c.name, c.kind, m.role, m.joined_at FROM circle_members m JOIN circles c ON c.id = m.circle_id "
                            "WHERE m.tenant_id = ?", tenant_id),
            "support": rows("SELECT t.id, t.category, t.subject, t.status, m.from_support, m.text, m.at FROM tickets t "
                            "JOIN ticket_messages m ON m.ticket_id = t.id WHERE t.tenant_id = ? ORDER BY m.id", tenant_id),
            "messages_received": rows("SELECT from_name, text, summary, urgent, created_at, heard FROM messages WHERE to_tenant = ?", tenant_id),
        }


# ---------- Robot history ----------
def log_event(conn, device_id: str, event: str, detail: str = "") -> None:
    conn.execute("INSERT INTO device_events (device_id, event, detail, at) VALUES (?, ?, ?, ?)",
                 (device_id, event, detail[:120], int(time.time())))


def device_events(device_id: str, limit: int = 50) -> list[dict]:
    with get_conn() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT event, detail, at FROM device_events WHERE device_id = ? ORDER BY id DESC LIMIT ?", (device_id, limit))]


def unpair_device(tenant_id: str, device_id: str) -> bool:
    """Owner gives the robot up: it asks to be paired again (for a new owner)."""
    with get_conn() as conn:
        if conn.execute("DELETE FROM devices WHERE device_id = ? AND tenant_id = ?", (device_id, tenant_id)).rowcount != 1:
            return False
        conn.execute("UPDATE device_inventory SET pair_code = '' WHERE device_id = ?", (device_id,))
        conn.execute("UPDATE circle_members SET device_id = NULL WHERE device_id = ?", (device_id,))
        conn.execute("DELETE FROM alarms WHERE device_id = ?", (device_id,))
        log_event(conn, device_id, "unpaired", "by owner")
        return True


# ---------- Circles ----------
CIRCLE_MAX_MEMBERS = 50


def _invite_code() -> str:
    return "".join(secrets.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(8))


def create_circle(tenant_id: str, name: str, kind: str = "friends", college: str = "", batch: str = "", grad_year: int = 0) -> dict:
    cid = "cir_" + secrets.token_hex(5)
    now = int(time.time())
    with get_conn() as conn:
        conn.execute("INSERT INTO circles (id, name, kind, college, batch, grad_year, invite_code, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                     (cid, name, kind, college, batch, grad_year, _invite_code(), now))
        conn.execute("INSERT INTO circle_members (circle_id, tenant_id, role, joined_at) VALUES (?, ?, 'owner', ?)", (cid, tenant_id, now))
    return circle_detail(cid, tenant_id)


def member_role(circle_id: str, tenant_id: str) -> str | None:
    with get_conn() as conn:
        r = conn.execute("SELECT role FROM circle_members WHERE circle_id = ? AND tenant_id = ?", (circle_id, tenant_id)).fetchone()
    return r["role"] if r else None


def circle_detail(circle_id: str, viewer: str) -> dict | None:
    with get_conn() as conn:
        c = conn.execute("SELECT * FROM circles WHERE id = ?", (circle_id,)).fetchone()
        me = conn.execute("SELECT * FROM circle_members WHERE circle_id = ? AND tenant_id = ?", (circle_id, viewer)).fetchone()
        if not c or not me:
            return None
        members = [dict(r) for r in conn.execute(
            "SELECT m.tenant_id, m.role, m.joined_at, t.owner_name AS name FROM circle_members m "
            "JOIN tenants t ON t.tenant_id = m.tenant_id WHERE m.circle_id = ? ORDER BY m.joined_at", (circle_id,))]
    saved = saved_names(viewer)
    for m in members:
        m.update(real_name=m["name"], name=saved.get(m["tenant_id"], m["name"]))
    d = dict(c)
    if me["role"] == "member":
        d.pop("invite_code")  # only owner and admins share the invite
    d.update(my_role=me["role"], muted=bool(me["muted"]), device_id=me["device_id"], members=members)
    return d


def saved_names(tenant_id: str) -> dict[str, str]:
    """{account: the name this account saved for it}"""
    with get_conn() as conn:
        return {r["other_id"]: r["name"] for r in conn.execute("SELECT other_id, name FROM contact_names WHERE tenant_id = ? AND name != ''", (tenant_id,))}


def save_name(tenant_id: str, other_id: str, name: str, phone: str | None = None) -> None:
    """Empty name: back to their own. phone None: as it was. Messages and calls already in the lists follow."""
    with get_conn() as conn:
        conn.execute("INSERT INTO contact_names (tenant_id, other_id, name, phone) VALUES (?, ?, ?, ?) ON CONFLICT (tenant_id, other_id) "
                     "DO UPDATE SET name = excluded.name, phone = CASE WHEN ? THEN phone ELSE excluded.phone END",
                     (tenant_id, other_id, name, phone or "", phone is None))
        conn.execute("DELETE FROM contact_names WHERE tenant_id = ? AND name = '' AND phone = ''", (tenant_id,))
        shown = name or conn.execute("SELECT owner_name FROM tenants WHERE tenant_id = ?", (other_id,)).fetchone()["owner_name"]
        conn.execute("UPDATE messages SET from_name = ? WHERE to_tenant = ? AND from_tenant = ?", (shown, tenant_id, other_id))
        conn.execute("UPDATE calls SET peer = ? WHERE tenant_id = ? AND peer_id = ?", (shown, tenant_id, other_id))


def saved_phones(tenant_id: str) -> dict[str, str]:
    with get_conn() as conn:
        return {r["other_id"]: r["phone"] for r in conn.execute("SELECT other_id, phone FROM contact_names WHERE tenant_id = ?", (tenant_id,))}


def person_code(tenant_id: str, new: bool = False) -> str:
    """ASHA-T4W9. Only good for asking: the owner still has to accept."""
    with get_conn() as conn:
        t = conn.execute("SELECT people_code, owner_name FROM tenants WHERE tenant_id = ?", (tenant_id,)).fetchone()
        if t["people_code"] and not new:
            return t["people_code"]
        first = re.sub(r"[^A-Z]", "", t["owner_name"].split()[0].upper())[:8] if t["owner_name"].split() else ""
        while True:
            code = f"{first or 'HARI'}-{_invite_code()[:4]}"
            if not conn.execute("SELECT 1 FROM tenants WHERE people_code = ?", (code,)).fetchone():
                break
        conn.execute("UPDATE tenants SET people_code = ? WHERE tenant_id = ?", (code, tenant_id))
        return code


def tenant_by_code(code: str) -> dict | None:
    with get_conn() as conn:
        r = conn.execute("SELECT tenant_id FROM tenants WHERE people_code = ? AND people_code != ''", (code.strip().upper(),)).fetchone()
    return get_tenant_by_id(r["tenant_id"]) if r else None


def links(tenant_id: str) -> list[dict]:
    """[{id, name, at, accepted, mine}]: people connected to this account, and requests both ways (mine = I asked)."""
    with get_conn() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT t.tenant_id AS id, t.owner_name AS name, l.at, l.accepted, l.tenant_id = ? AS mine FROM people_links l "
            "JOIN tenants t ON t.tenant_id = CASE WHEN l.tenant_id = ? THEN l.other_id ELSE l.tenant_id END "
            "WHERE l.tenant_id = ? OR l.other_id = ? ORDER BY t.owner_name COLLATE NOCASE", (tenant_id,) * 4)]


def linked(a: str, b: str) -> bool:
    with get_conn() as conn:
        return conn.execute("SELECT 1 FROM people_links WHERE accepted = 1 AND ((tenant_id = ? AND other_id = ?) OR (tenant_id = ? AND other_id = ?))",
                            (a, b, b, a)).fetchone() is not None


def ask_link(tenant_id: str, other_id: str) -> bool:
    """Ask to connect. True if they are connected now, because the other one had asked already."""
    if accept_link(tenant_id, other_id):
        return True
    with get_conn() as conn:
        conn.execute("INSERT OR IGNORE INTO people_links (tenant_id, other_id, at) VALUES (?, ?, ?)", (tenant_id, other_id, int(time.time())))
    return False


def accept_link(tenant_id: str, asked_by: str) -> bool:
    with get_conn() as conn:
        return conn.execute("UPDATE people_links SET accepted = 1 WHERE tenant_id = ? AND other_id = ?", (asked_by, tenant_id)).rowcount == 1


def remove_link(a: str, b: str) -> None:
    with get_conn() as conn:
        conn.execute("DELETE FROM people_links WHERE (tenant_id = ? AND other_id = ?) OR (tenant_id = ? AND other_id = ?)", (a, b, b, a))


def outside_robots(tenant_id: str) -> list[dict]:
    """The robots people outside may see. ref stands in for the ID on the sticker, which stays private."""
    with get_conn() as conn:
        return [dict(r) for r in conn.execute("SELECT rowid AS ref, device_id, name, room FROM devices WHERE tenant_id = ? AND shared = 1 ORDER BY name",
                                              (home_id(tenant_id),))]


def share_device(device_id: str, on: bool) -> None:
    with get_conn() as conn:
        conn.execute("UPDATE devices SET shared = ? WHERE device_id = ?", (int(on), device_id))


def my_circles(tenant_id: str) -> list[dict]:
    with get_conn() as conn:
        ids = [r["circle_id"] for r in conn.execute(
            "SELECT circle_id FROM circle_members WHERE tenant_id = ? ORDER BY joined_at", (tenant_id,))]
    return [c for c in (circle_detail(i, tenant_id) for i in ids) if c]


def join_circle(tenant_id: str, code: str) -> tuple[dict | None, str]:
    """(circle, "") or (None, reason)."""
    with get_conn() as conn:
        c = conn.execute("SELECT id FROM circles WHERE invite_code = ?", (code.strip().upper(),)).fetchone()
        if not c:
            return None, "That invite code is not valid"
        if conn.execute("SELECT 1 FROM circle_members WHERE circle_id = ? AND tenant_id = ?", (c["id"], tenant_id)).fetchone():
            return None, "You are already in this circle"
        if conn.execute("SELECT COUNT(*) FROM circle_members WHERE circle_id = ?", (c["id"],)).fetchone()[0] >= CIRCLE_MAX_MEMBERS:
            return None, f"This circle is full ({CIRCLE_MAX_MEMBERS})"
        conn.execute("INSERT INTO circle_members (circle_id, tenant_id, joined_at) VALUES (?, ?, ?)", (c["id"], tenant_id, int(time.time())))
    return circle_detail(c["id"], tenant_id), ""


def update_circle(circle_id: str, **fields) -> None:
    allowed = {k: v for k, v in fields.items() if k in ("name", "college", "batch", "grad_year") and v is not None}
    if not allowed:
        return
    with get_conn() as conn:
        conn.execute(f"UPDATE circles SET {', '.join(k + ' = ?' for k in allowed)} WHERE id = ?", (*allowed.values(), circle_id))


def new_invite_code(circle_id: str) -> str:
    code = _invite_code()
    with get_conn() as conn:
        conn.execute("UPDATE circles SET invite_code = ? WHERE id = ?", (code, circle_id))
    return code


def set_membership(circle_id: str, tenant_id: str, muted: bool | None = None, device_id: str | None = "") -> None:
    """device_id "" = leave as is, None = any robot."""
    with get_conn() as conn:
        if muted is not None:
            conn.execute("UPDATE circle_members SET muted = ? WHERE circle_id = ? AND tenant_id = ?", (int(muted), circle_id, tenant_id))
        if device_id != "":
            conn.execute("UPDATE circle_members SET device_id = ? WHERE circle_id = ? AND tenant_id = ?", (device_id, circle_id, tenant_id))


def set_role(circle_id: str, tenant_id: str, role: str) -> bool:
    with get_conn() as conn:
        return conn.execute("UPDATE circle_members SET role = ? WHERE circle_id = ? AND tenant_id = ? AND role != 'owner'",
                            (role, circle_id, tenant_id)).rowcount == 1


def leave_circle(circle_id: str, tenant_id: str) -> None:
    """Owner leaving hands the circle to the longest-standing admin, else member; last one out deletes it.
    Shared memories stay with the circle."""
    with get_conn() as conn:
        me = conn.execute("SELECT role FROM circle_members WHERE circle_id = ? AND tenant_id = ?", (circle_id, tenant_id)).fetchone()
        if not me:
            return
        conn.execute("DELETE FROM circle_members WHERE circle_id = ? AND tenant_id = ?", (circle_id, tenant_id))
        if me["role"] != "owner":
            return
        nxt = conn.execute("SELECT tenant_id FROM circle_members WHERE circle_id = ? "
                           "ORDER BY role = 'admin' DESC, joined_at LIMIT 1", (circle_id,)).fetchone()
        if nxt:
            conn.execute("UPDATE circle_members SET role = 'owner' WHERE circle_id = ? AND tenant_id = ?", (circle_id, nxt["tenant_id"]))
        else:
            conn.execute("DELETE FROM circles WHERE id = ?", (circle_id,))


def delete_circle(circle_id: str) -> None:
    with get_conn() as conn:
        conn.execute("DELETE FROM circles WHERE id = ?", (circle_id,))


def block_user(tenant_id: str, blocked: str) -> None:
    with get_conn() as conn:
        conn.execute("INSERT OR IGNORE INTO user_blocks (tenant_id, blocked, created_at) VALUES (?, ?, ?)", (tenant_id, blocked, int(time.time())))


def unblock_user(tenant_id: str, blocked: str) -> None:
    with get_conn() as conn:
        conn.execute("DELETE FROM user_blocks WHERE tenant_id = ? AND blocked = ?", (tenant_id, blocked))


def blocked_list(tenant_id: str) -> list[dict]:
    with get_conn() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT b.blocked AS tenant_id, t.owner_name AS name FROM user_blocks b JOIN tenants t ON t.tenant_id = b.blocked "
            "WHERE b.tenant_id = ?", (tenant_id,))]


def is_blocked(a: str, b: str) -> bool:
    """Either side blocked the other."""
    with get_conn() as conn:
        return conn.execute("SELECT 1 FROM user_blocks WHERE (tenant_id = ? AND blocked = ?) OR (tenant_id = ? AND blocked = ?)",
                            (a, b, b, a)).fetchone() is not None


def share_circle(a: str, b: str) -> str | None:
    """A circle both accounts are in (for messages), or None."""
    with get_conn() as conn:
        r = conn.execute("SELECT m1.circle_id FROM circle_members m1 JOIN circle_members m2 ON m1.circle_id = m2.circle_id "
                         "WHERE m1.tenant_id = ? AND m2.tenant_id = ? LIMIT 1", (a, b)).fetchone()
    return r["circle_id"] if r else None


# ---------- Messages ----------
MESSAGE_INBOX_MAX = 200


def add_message(to_tenant: str, from_name: str, text: str, from_tenant: str | None = None,
                circle_id: str | None = None, to_device: str | None = None, deliver_at: int = 0, audio: str = "") -> int:
    from_name = saved_names(to_tenant).get(from_tenant, from_name)
    with get_conn() as conn:
        cur = conn.execute("INSERT INTO messages (to_tenant, to_device, from_tenant, from_name, circle_id, text, created_at, deliver_at, audio, pushed) "
                           "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0)",
                           (to_tenant, to_device, from_tenant, from_name, circle_id, text, int(time.time()), deliver_at, audio))
        conn.execute("DELETE FROM messages WHERE to_tenant = ? AND id NOT IN "
                     "(SELECT id FROM messages WHERE to_tenant = ? ORDER BY id DESC LIMIT ?)", (to_tenant, to_tenant, MESSAGE_INBOX_MAX))
        return cur.lastrowid


def inbox(tenant_id: str, limit: int = 100) -> list[dict]:
    with get_conn() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT m.id, m.from_name, m.from_tenant, m.text, m.created_at, m.heard, m.circle_id, c.name AS circle_name, m.to_device, "
            "m.audio != '' AS voice, m.summary, m.urgent, COALESCE(m.from_tenant, m.to_tenant) != m.to_tenant AS from_other "
            "FROM messages m LEFT JOIN circles c ON c.id = m.circle_id WHERE m.to_tenant = ? AND m.deliver_at <= ? "
            "ORDER BY m.id DESC LIMIT ?", (tenant_id, int(time.time()), limit))]


def messages_to_announce(device_id: str) -> list[dict]:
    """Unheard messages this robot should speak: for this robot, or for its owner from a circle that is
    not muted and either picked this robot or any robot."""
    with get_conn() as conn:
        dev = conn.execute("SELECT tenant_id FROM devices WHERE device_id = ?", (device_id,)).fetchone()
        if not dev:
            return []
        return [dict(r) for r in conn.execute(
            "SELECT m.* FROM messages m LEFT JOIN circle_members cm ON cm.circle_id = m.circle_id AND cm.tenant_id = m.to_tenant "
            "WHERE m.to_tenant = ? AND m.heard = 0 AND m.deliver_at <= ? AND ("
            "  m.to_device = ? OR (m.to_device IS NULL AND m.circle_id IS NULL) OR "
            "  (m.circle_id IS NOT NULL AND COALESCE(cm.muted, 0) = 0 AND (cm.device_id IS NULL OR cm.device_id = ?))"
            ") ORDER BY m.urgent DESC, m.id", (dev["tenant_id"], int(time.time()), device_id, device_id))]


def unheard_messages(tenant_id: str) -> list[dict]:
    with get_conn() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM messages WHERE to_tenant = ? AND heard = 0 AND deliver_at <= ? ORDER BY urgent DESC, id",
                                              (tenant_id, int(time.time())))]


def mark_heard(tenant_id: str, ids: list[int] | None = None) -> None:
    with get_conn() as conn:
        if ids is None:
            conn.execute("UPDATE messages SET heard = 1 WHERE to_tenant = ?", (tenant_id,))
        else:
            conn.executemany("UPDATE messages SET heard = 1 WHERE id = ? AND to_tenant = ?", [(i, tenant_id) for i in ids])


def delete_inbox_message(tenant_id: str, message_id: int) -> bool:
    with get_conn() as conn:
        return conn.execute("DELETE FROM messages WHERE id = ? AND to_tenant = ?", (message_id, tenant_id)).rowcount == 1


# ---------- Quiet hours ----------
def set_quiet_hours(tenant_id: str, start: str, end: str) -> None:
    with get_conn() as conn:
        conn.execute("UPDATE tenants SET quiet_start = ?, quiet_end = ? WHERE tenant_id = ?", (start, end, tenant_id))


# ---------- Billing ----------
DEFAULT_PLANS = [
    {"id": "monthly", "name": "Harikson Plus (1 month)", "price": 199, "days": 30},
    {"id": "yearly", "name": "Harikson Plus (1 year)", "price": 1999, "days": 365},
]


def plans() -> list[dict]:
    return get_setting("plans", None) or DEFAULT_PLANS


def create_payment(order_id: str, tenant_id: str, plan: dict, customer_state: str) -> None:
    with get_conn() as conn:
        conn.execute("INSERT INTO payments (order_id, tenant_id, plan_id, plan_name, days, amount, customer_state, created_at) "
                     "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                     (order_id, tenant_id, plan["id"], plan["name"], plan["days"], plan["price"], customer_state, int(time.time())))


def get_payment(order_id: str) -> dict | None:
    with get_conn() as conn:
        r = conn.execute("SELECT * FROM payments WHERE order_id = ?", (order_id,)).fetchone()
    return dict(r) if r else None


def _fy(ts: int) -> str:
    t = time.gmtime(ts + 19800)  # India time
    y = t.tm_year if t.tm_mon >= 4 else t.tm_year - 1
    return f"{y}-{str(y + 1)[2:]}"


def mark_paid(order_id: str, paid_amount: float) -> str:
    """Activate once. Returns 'paid' (just now), 'already', 'mismatch' or 'unknown'."""
    now = int(time.time())
    with get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")  # one activation even if webhook and verify race
        p = conn.execute("SELECT * FROM payments WHERE order_id = ?", (order_id,)).fetchone()
        if not p:
            return "unknown"
        if p["status"] in ("paid", "refunded"):
            return "already"
        if abs(float(paid_amount) - p["amount"]) > 0.01:
            conn.execute("UPDATE payments SET status = 'failed', note = ? WHERE order_id = ?",
                         (f"amount {paid_amount} != {p['amount']}", order_id))
            return "mismatch"
        fy = _fy(now)
        n = conn.execute("SELECT COUNT(*) FROM payments WHERE invoice_no LIKE ?", (f"HK/{fy}/%",)).fetchone()[0] + 1
        conn.execute("UPDATE payments SET status = 'paid', paid_at = ?, invoice_no = ? WHERE order_id = ?",
                     (now, f"HK/{fy}/{n:05d}", order_id))
        t = conn.execute("SELECT plan_until FROM tenants WHERE tenant_id = ?", (p["tenant_id"],)).fetchone()
        conn.execute("UPDATE tenants SET plan = ?, plan_until = ? WHERE tenant_id = ?",
                     (p["plan_id"], max(now, t["plan_until"]) + p["days"] * 86400, p["tenant_id"]))
        return "paid"


def mark_refunded(order_id: str, note: str) -> dict | None:
    """Undo the days the payment added (never below now)."""
    now = int(time.time())
    with get_conn() as conn:
        p = conn.execute("SELECT * FROM payments WHERE order_id = ? AND status = 'paid'", (order_id,)).fetchone()
        if not p:
            return None
        conn.execute("UPDATE payments SET status = 'refunded', note = ? WHERE order_id = ?", (note[:200], order_id))
        conn.execute("UPDATE tenants SET plan_until = MAX(?, plan_until - ?) WHERE tenant_id = ?",
                     (now, p["days"] * 86400, p["tenant_id"]))
        return dict(p)


def grant_days(tenant_id: str, days: int, note: str) -> bool:
    """Support credit: free days, recorded as a zero-amount payment."""
    now = int(time.time())
    with get_conn() as conn:
        t = conn.execute("SELECT plan_until FROM tenants WHERE tenant_id = ?", (tenant_id,)).fetchone()
        if not t:
            return False
        conn.execute("INSERT INTO payments (order_id, tenant_id, plan_id, plan_name, days, amount, status, created_at, paid_at, note) "
                     "VALUES (?, ?, 'credit', 'Free days (support)', ?, 0, 'paid', ?, ?, ?)",
                     ("credit_" + secrets.token_hex(6), tenant_id, days, now, now, note[:200]))
        conn.execute("UPDATE tenants SET plan = CASE WHEN plan = 'free' THEN 'credit' ELSE plan END, plan_until = ? WHERE tenant_id = ?",
                     (max(now, t["plan_until"]) + days * 86400, tenant_id))
        return True


def subscription(tenant_id: str) -> dict:
    with get_conn() as conn:
        t = conn.execute("SELECT plan, plan_until, phone, billing_state FROM tenants WHERE tenant_id = ?", (tenant_id,)).fetchone()
    active = bool(t) and t["plan_until"] > time.time()
    return {"plan": t["plan"] if active else "free", "until": t["plan_until"] if t else 0, "active": active,
            "phone": t["phone"] if t else "", "billing_state": t["billing_state"] if t else ""}


def set_billing_contact(tenant_id: str, phone: str, state: str) -> None:
    with get_conn() as conn:
        conn.execute("UPDATE tenants SET phone = ?, billing_state = ? WHERE tenant_id = ?", (phone, state, tenant_id))


def payments_for(tenant_id: str | None = None, limit: int = 500) -> list[dict]:
    q = ("SELECT p.*, t.email FROM payments p LEFT JOIN tenants t ON t.tenant_id = p.tenant_id "
         + ("WHERE p.tenant_id = ? " if tenant_id else "WHERE p.status != 'created' ") + "ORDER BY p.created_at DESC LIMIT ?")
    with get_conn() as conn:
        return [dict(r) for r in conn.execute(q, (tenant_id, limit) if tenant_id else (limit,))]


def revenue() -> dict:
    with get_conn() as conn:
        one = lambda q, *a: conn.execute(q, a).fetchone()[0] or 0  # noqa: E731
        return {"paid_total": one("SELECT SUM(amount) FROM payments WHERE status = 'paid'"),
                "refunded_total": one("SELECT SUM(amount) FROM payments WHERE status = 'refunded'"),
                "paid_30d": one("SELECT SUM(amount) FROM payments WHERE status = 'paid' AND paid_at > ?", int(time.time()) - 30 * 86400),
                "active_subscribers": one("SELECT COUNT(*) FROM tenants WHERE plan_until > ?", int(time.time()))}


# ---------- Shared Memory Vault ----------
VAULT_DIR = os.environ.get("HARIKSON_VAULT_DIR") or os.path.join(os.path.dirname(os.path.abspath(DB_PATH)), "vault")
VAULT_MB = int(os.environ.get("HARIKSON_VAULT_MB", "1024"))  # storage per circle
VAULT_RECOVER_DAYS = 30


def vault_path(circle_id: str, item_id: int) -> str:
    return os.path.join(VAULT_DIR, circle_id, str(item_id))


def vault_used(circle_id: str) -> int:
    with get_conn() as conn:
        return conn.execute("SELECT COALESCE(SUM(size), 0) FROM vault_items WHERE circle_id = ?", (circle_id,)).fetchone()[0]


def add_vault_item(circle_id: str, tenant_id: str, by_name: str, kind: str, mime: str, data: bytes,
                   caption: str, taken_at: int, unlock_at: int) -> int:
    now = int(time.time())
    with get_conn() as conn:
        cur = conn.execute("INSERT INTO vault_items (circle_id, tenant_id, by_name, kind, mime, size, caption, taken_at, unlock_at, created_at) "
                           "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                           (circle_id, tenant_id, by_name, kind, mime, len(data), caption, taken_at or now, unlock_at, now))
        item_id = cur.lastrowid
        if data:
            os.makedirs(os.path.join(VAULT_DIR, circle_id), exist_ok=True)
            tmp = vault_path(circle_id, item_id) + ".part"
            with open(tmp, "wb") as f:
                f.write(data)
            os.replace(tmp, vault_path(circle_id, item_id))
        return item_id


def vault_item(item_id: int) -> dict | None:
    with get_conn() as conn:
        r = conn.execute("SELECT * FROM vault_items WHERE id = ?", (item_id,)).fetchone()
    return dict(r) if r else None


def vault_list(circle_id: str, viewer: str, deleted: bool = False) -> list[dict]:
    """Timeline, newest first. A locked capsule shows only who, when it opens, and no content (except to its uploader)."""
    now, saved = int(time.time()), saved_names(viewer)
    with get_conn() as conn:
        rows = [dict(r) for r in conn.execute(
            "SELECT * FROM vault_items WHERE circle_id = ? AND (deleted_at > 0) = ? ORDER BY taken_at DESC, id DESC",
            (circle_id, 1 if deleted else 0))]
        for r in rows:
            r["locked"] = r["unlock_at"] > now
            r["comments"] = [dict(c) for c in conn.execute(
                "SELECT id, tenant_id, by_name, text, created_at FROM vault_comments WHERE item_id = ? ORDER BY id", (r["id"],))]
            r["reactions"] = {e["emoji"]: e["n"] for e in conn.execute(
                "SELECT emoji, COUNT(*) AS n FROM vault_reactions WHERE item_id = ? GROUP BY emoji", (r["id"],))}
            mine = conn.execute("SELECT emoji FROM vault_reactions WHERE item_id = ? AND tenant_id = ?", (r["id"], viewer)).fetchone()
            r["my_reaction"] = mine["emoji"] if mine else ""
            for x in (r, *r["comments"]):
                x["by_name"] = saved.get(x["tenant_id"], x["by_name"])
            if r["locked"] and r["tenant_id"] != viewer:
                r.update(caption="", comments=[], reactions={}, mime="", size=0)
    return rows


def update_vault_item(item_id: int, **fields) -> None:
    allowed = {k: v for k, v in fields.items() if k in ("caption", "archived", "deleted_at", "taken_at", "removed") and v is not None}
    if allowed:
        with get_conn() as conn:
            conn.execute(f"UPDATE vault_items SET {', '.join(f'{k} = ?' for k in allowed)} WHERE id = ?", (*allowed.values(), item_id))


def add_vault_comment(item_id: int, tenant_id: str, by_name: str, text: str) -> None:
    with get_conn() as conn:
        conn.execute("INSERT INTO vault_comments (item_id, tenant_id, by_name, text, created_at) VALUES (?, ?, ?, ?, ?)",
                     (item_id, tenant_id, by_name, text, int(time.time())))


def delete_vault_comment(comment_id: int, tenant_id: str, is_admin: bool) -> bool:
    with get_conn() as conn:
        return conn.execute("DELETE FROM vault_comments WHERE id = ? AND (tenant_id = ? OR ?)",
                            (comment_id, tenant_id, int(is_admin))).rowcount > 0


def set_vault_reaction(item_id: int, tenant_id: str, emoji: str) -> None:
    with get_conn() as conn:
        if emoji:
            conn.execute("INSERT OR REPLACE INTO vault_reactions (item_id, tenant_id, emoji) VALUES (?, ?, ?)", (item_id, tenant_id, emoji))
        else:
            conn.execute("DELETE FROM vault_reactions WHERE item_id = ? AND tenant_id = ?", (item_id, tenant_id))


def purge_vault() -> int:
    """Remove items deleted more than 30 days ago, and folders of circles that no longer exist."""
    import shutil
    cutoff = int(time.time()) - VAULT_RECOVER_DAYS * 86400
    with get_conn() as conn:
        old = [dict(r) for r in conn.execute("SELECT id, circle_id FROM vault_items WHERE deleted_at > 0 AND deleted_at < ?", (cutoff,))]
        conn.execute("DELETE FROM vault_items WHERE deleted_at > 0 AND deleted_at < ?", (cutoff,))
        circles = {r["id"] for r in conn.execute("SELECT id FROM circles")}
    for r in old:
        try:
            os.remove(vault_path(r["circle_id"], r["id"]))
        except FileNotFoundError:
            pass
    if os.path.isdir(VAULT_DIR):
        for d in os.listdir(VAULT_DIR):
            if d not in circles:
                shutil.rmtree(os.path.join(VAULT_DIR, d), ignore_errors=True)
    return len(old)


# ---------- Convocation: dates and polls ----------
def circle_dates(circle_id: str) -> list[dict]:
    with get_conn() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM circle_dates WHERE circle_id = ? ORDER BY month, day", (circle_id,))]


def add_circle_date(circle_id: str, tenant_id: str, label: str, month: int, day: int) -> int:
    with get_conn() as conn:
        return conn.execute("INSERT INTO circle_dates (circle_id, tenant_id, label, month, day) VALUES (?, ?, ?, ?, ?)",
                            (circle_id, tenant_id, label, month, day)).lastrowid


def delete_circle_date(date_id: int, circle_id: str) -> None:
    with get_conn() as conn:
        conn.execute("DELETE FROM circle_dates WHERE id = ? AND circle_id = ?", (date_id, circle_id))


def dates_on(month: int, day: int) -> list[dict]:
    with get_conn() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM circle_dates WHERE month = ? AND day = ?", (month, day))]


def circle_member_ids(circle_id: str) -> list[str]:
    with get_conn() as conn:
        return [r["tenant_id"] for r in conn.execute("SELECT tenant_id FROM circle_members WHERE circle_id = ?", (circle_id,))]


def create_poll(circle_id: str, tenant_id: str, question: str, options: list[str], closes_at: int, reunion: dict | None = None) -> int:
    with get_conn() as conn:
        return conn.execute("INSERT INTO polls (circle_id, tenant_id, question, options_json, closes_at, created_at, reunion_json) VALUES (?, ?, ?, ?, ?, ?, ?)",
                            (circle_id, tenant_id, question, json.dumps(options), closes_at, int(time.time()), json.dumps(reunion) if reunion else "")).lastrowid


def fix_reunion(poll_id: int, plan: dict) -> None:
    """The day is decided: voting ends."""
    with get_conn() as conn:
        conn.execute("UPDATE polls SET reunion_json = ?, closes_at = MIN(closes_at, ?) WHERE id = ?", (json.dumps(plan), int(time.time()), poll_id))


def get_poll(poll_id: int) -> dict | None:
    with get_conn() as conn:
        r = conn.execute("SELECT * FROM polls WHERE id = ?", (poll_id,)).fetchone()
    return dict(r) if r else None


def circle_polls(circle_id: str, viewer: str) -> list[dict]:
    with get_conn() as conn:
        out = []
        for p in conn.execute("SELECT * FROM polls WHERE circle_id = ? ORDER BY id DESC LIMIT 20", (circle_id,)):
            p = dict(p)
            p["options"] = json.loads(p.pop("options_json"))
            p["reunion"] = json.loads(p.pop("reunion_json") or "null")
            counts = dict(conn.execute("SELECT choice, COUNT(*) FROM poll_votes WHERE poll_id = ? GROUP BY choice", (p["id"],)).fetchall())
            p["votes"] = [counts.get(i, 0) for i in range(len(p["options"]))]
            mine = conn.execute("SELECT choice FROM poll_votes WHERE poll_id = ? AND tenant_id = ?", (p["id"], viewer)).fetchone()
            p["my_vote"] = mine["choice"] if mine else None
            p["closed"] = p["closes_at"] <= time.time()
            out.append(p)
        return out


def vote(poll_id: int, tenant_id: str, choice: int) -> None:
    with get_conn() as conn:
        conn.execute("INSERT OR REPLACE INTO poll_votes (poll_id, tenant_id, choice) VALUES (?, ?, ?)", (poll_id, tenant_id, choice))


def delete_poll(poll_id: int) -> None:
    with get_conn() as conn:
        conn.execute("DELETE FROM polls WHERE id = ?", (poll_id,))


def scheduled_messages_from(tenant_id: str) -> list[dict]:
    """Time-capsule messages this account sent that are not delivered yet (one row per send)."""
    with get_conn() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT MIN(m.id) AS id, m.text, m.deliver_at, m.circle_id, c.name AS circle_name, COUNT(*) AS recipients "
            "FROM messages m LEFT JOIN circles c ON c.id = m.circle_id WHERE m.from_tenant = ? AND m.deliver_at > ? "
            "GROUP BY m.text, m.deliver_at, m.circle_id ORDER BY m.deliver_at", (tenant_id, int(time.time())))]


def cancel_scheduled(tenant_id: str, message_id: int) -> int:
    with get_conn() as conn:
        m = conn.execute("SELECT text, deliver_at, circle_id FROM messages WHERE id = ? AND from_tenant = ? AND deliver_at > ?",
                         (message_id, tenant_id, int(time.time()))).fetchone()
        if not m:
            return 0
        return conn.execute("DELETE FROM messages WHERE from_tenant = ? AND text = ? AND deliver_at = ? AND circle_id IS ?",
                            (tenant_id, m["text"], m["deliver_at"], m["circle_id"])).rowcount


# ---------- Recorded voice messages (one file per recording, shared by its recipients) ----------
VOICE_DIR = os.environ.get("HARIKSON_VOICE_DIR") or os.path.join(os.path.dirname(os.path.abspath(DB_PATH)), "voice")
VOICE_KEEP_DAYS = int(os.environ.get("HARIKSON_VOICE_DAYS", "90"))


def save_voice(wav: bytes) -> str:
    os.makedirs(VOICE_DIR, mode=0o700, exist_ok=True)
    token = secrets.token_hex(16)
    with open(voice_path(token), "wb") as f:
        f.write(wav)
    return token


def voice_path(token: str) -> str:
    return os.path.join(VOICE_DIR, token + ".wav")


def describe_voice(token: str, text: str, summary: str, urgent: bool) -> None:
    with get_conn() as conn:
        conn.execute("UPDATE messages SET text = ?, summary = ?, urgent = ? WHERE audio = ?", (text, summary, int(urgent), token))


def inbox_message(tenant_id: str, message_id: int) -> dict | None:
    with get_conn() as conn:
        r = conn.execute("SELECT * FROM messages WHERE id = ? AND to_tenant = ? AND deliver_at <= ?",
                         (message_id, tenant_id, int(time.time()))).fetchone()
    return dict(r) if r else None


def purge_voice() -> int:
    """Recordings older than VOICE_KEEP_DAYS go (the transcript stays), and files no message uses any more."""
    now = time.time()
    with get_conn() as conn:
        conn.execute("UPDATE messages SET audio = '' WHERE audio != '' AND MAX(created_at, deliver_at) < ?", (int(now) - VOICE_KEEP_DAYS * 86400,))
        used = {r["audio"] + ".wav" for r in conn.execute("SELECT DISTINCT audio FROM messages WHERE audio != ''")}
    gone = 0
    for f in os.listdir(VOICE_DIR) if os.path.isdir(VOICE_DIR) else []:
        path = os.path.join(VOICE_DIR, f)
        if f not in used and os.path.getmtime(path) < now - 3600:  # an hour: never race a message being saved
            os.remove(path)
            gone += 1
    return gone


def set_away(tenant_id: str, on: bool, note: str = "") -> None:
    with get_conn() as conn:
        conn.execute("UPDATE tenants SET away = ?, away_note = ? WHERE tenant_id = ?", (int(on), note if on else "", tenant_id))


# ---------- Calls (history only: call audio is never stored) ----------
CALL_MODES = ("receptionist", "ring", "off")  # unanswered: take a message / just ring / nobody from outside


def set_call_mode(tenant_id: str, mode: str) -> None:
    with get_conn() as conn:
        conn.execute("UPDATE tenants SET call_mode = ? WHERE tenant_id = ?", (mode, tenant_id))


def ring_devices(tenant_id: str, circle_id: str | None, outside: bool = True) -> list[str]:
    """Robots of this account that a call from this circle may ring (same choice as for messages).
    outside: the caller lives in another home, so not the robots that are hidden from people."""
    with get_conn() as conn:
        return [r[0] for r in conn.execute(
            "SELECT d.device_id FROM devices d LEFT JOIN circle_members cm ON cm.circle_id = ? AND cm.tenant_id = d.tenant_id "
            "WHERE d.tenant_id = ? AND COALESCE(cm.muted, 0) = 0 AND (cm.device_id IS NULL OR cm.device_id = d.device_id) AND (d.shared = 1 OR NOT ?)",
            (circle_id, home_id(tenant_id), outside))]


def add_call(tenant_id: str, peer: str, direction: str, result: str, started_at: int, seconds: int, peer_id: str = "") -> None:
    with get_conn() as conn:
        if not conn.execute("SELECT 1 FROM tenants WHERE tenant_id = ?", (tenant_id,)).fetchone():
            return  # account deleted during the call
        conn.execute("INSERT INTO calls (tenant_id, peer, direction, result, started_at, seconds, peer_id) VALUES (?,?,?,?,?,?,?)",
                     (tenant_id, peer, direction, result, started_at, seconds, peer_id))
        conn.execute("DELETE FROM calls WHERE tenant_id = ? AND id NOT IN (SELECT id FROM calls WHERE tenant_id = ? ORDER BY id DESC LIMIT 200)",
                     (tenant_id, tenant_id))


def call_history(tenant_id: str, limit: int = 30) -> list[dict]:
    with get_conn() as conn:
        return [dict(r) for r in conn.execute("SELECT id, peer, peer_id, direction, result, started_at, seconds FROM calls WHERE tenant_id = ? "
                                              "ORDER BY id DESC LIMIT ?", (tenant_id, limit))]


# ---------- Family profiles ----------
PROFILE_MAX = 10


def profiles(tenant_id: str) -> list[dict]:
    with get_conn() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT id, name, role, can_message, can_settings, quiet_start, quiet_end, account_id FROM profiles WHERE tenant_id = ? ORDER BY id", (tenant_id,))]


def add_profile(tenant_id: str, name: str, role: str, pin: str) -> tuple[int, str]:
    """(id, "") or (0, reason)."""
    with get_conn() as conn:
        have = conn.execute("SELECT name, role FROM profiles WHERE tenant_id = ?", (tenant_id,)).fetchall()
        if len(have) >= PROFILE_MAX:
            return 0, f"Up to {PROFILE_MAX} family members"
        if any(h["name"].lower() == name.lower() for h in have):
            return 0, "That name is already used"
        if role == "owner" and any(h["role"] == "owner" for h in have):
            return 0, "The owner profile already exists"
        return conn.execute("INSERT INTO profiles (tenant_id, name, role, pin_hash, created_at) VALUES (?, ?, ?, ?, ?)",
                            (tenant_id, name, role, _hash_password(pin), int(time.time()))).lastrowid, ""


def check_pin(tenant_id: str, profile_id: int, pin: str) -> bool:
    with get_conn() as conn:
        r = conn.execute("SELECT pin_hash FROM profiles WHERE id = ? AND tenant_id = ?", (profile_id, tenant_id)).fetchone()
    return bool(r) and verify_password(pin, r["pin_hash"])


def update_profile(tenant_id: str, profile_id: int, **fields) -> None:
    if "pin" in fields:
        fields["pin_hash"] = _hash_password(fields.pop("pin"))
    allowed = {k: v for k, v in fields.items() if k in ("pin_hash", "can_message", "can_settings", "quiet_start", "quiet_end")}
    if allowed:
        with get_conn() as conn:
            conn.execute(f"UPDATE profiles SET {', '.join(f'{k} = ?' for k in allowed)} WHERE id = ? AND tenant_id = ?",
                         (*allowed.values(), profile_id, tenant_id))


def delete_profile(tenant_id: str, profile_id: int) -> bool:
    """Their private memories and conversations go with them."""
    with get_conn() as conn:
        if not conn.execute("DELETE FROM profiles WHERE id = ? AND tenant_id = ?", (profile_id, tenant_id)).rowcount:
            return False
        conn.execute("DELETE FROM memories WHERE tenant_id = ? AND profile_id = ?", (tenant_id, profile_id))
        conn.execute("DELETE FROM memory_no WHERE tenant_id = ? AND profile_id = ?", (tenant_id, profile_id))
        conn.execute("DELETE FROM conversations WHERE tenant_id = ? AND profile_id = ?", (tenant_id, profile_id))
        return True


# ---------- Firmware rollout ----------
OTA_MAX_FAILS = 3  # then this robot is left alone for that version


def tenant_by_email(email: str) -> str:
    with get_conn() as conn:
        r = conn.execute("SELECT tenant_id FROM tenants WHERE email = ?", (email.lower(),)).fetchone()
    return r["tenant_id"] if r else ""


def set_release(version: str, rollout: int | None = None, paused: bool | None = None, model: str = "harikson") -> bool:
    with get_conn() as conn:
        return conn.execute("UPDATE firmware_releases SET rollout = COALESCE(?, rollout), paused = COALESCE(?, paused) WHERE version = ? AND model = ?",
                            (rollout, None if paused is None else int(paused), version, model)).rowcount == 1


def release_for(fw: str, device_id: str = "") -> dict | None:
    """Newest release this robot may have: not paused, inside the rollout share, not failed too often."""
    with get_conn() as conn:
        rows = [dict(r) for r in conn.execute(
            "SELECT r.*, COALESCE(o.fails, 0) AS fails FROM firmware_releases r LEFT JOIN ota_status o "
            "ON o.version = r.version AND o.device_id = ? WHERE r.paused = 0 AND r.model = ?", (device_id, device_model(device_id)))]
    ok = [r for r in rows if version_key(r["version"]) and version_key(r["version"]) > version_key(fw) and r["fails"] < OTA_MAX_FAILS
          and int(hashlib.sha256(f"{device_id}/{r['version']}".encode()).hexdigest(), 16) % 100 < r["rollout"]]
    return max(ok, key=lambda r: version_key(r["version"]), default=None)


def ota_mark(device_id: str, version: str, state: str) -> None:
    with get_conn() as conn:
        conn.execute("INSERT INTO ota_status (device_id, version, state, at) VALUES (?, ?, ?, ?) "
                     "ON CONFLICT(device_id, version) DO UPDATE SET state = excluded.state, at = excluded.at", (device_id, version, state, int(time.time())))


def ota_seen(device_id: str, fw: str) -> str:
    """The robot came online running `fw`: did its update work? Returns a version that was just paused for failing, or ""."""
    now, stop, model = int(time.time()), "", device_model(device_id)
    with get_conn() as conn:
        conn.execute("UPDATE ota_status SET state = 'updated', at = ? WHERE device_id = ? AND version = ? AND state != 'updated'", (now, device_id, fw))
        for r in conn.execute("SELECT version FROM ota_status WHERE device_id = ? AND (state = 'downloading' OR state = 'updated' AND version != ?)",
                              (device_id, fw)).fetchall():
            v = r["version"]
            if version_key(v) <= version_key(fw):
                continue
            # it fetched (or ran) the newer build and is back on the old one: rolled back, or the download broke
            conn.execute("UPDATE ota_status SET state = 'failed', fails = fails + 1, at = ? WHERE device_id = ? AND version = ?", (now, device_id, v))
            log_event(conn, device_id, "update failed", f"{v}, still on {fw}")
            n = conn.execute("SELECT SUM(state = 'failed') AS bad, SUM(state = 'updated') AS good FROM ota_status o WHERE version = ? "
                             "AND COALESCE((SELECT model FROM device_inventory i WHERE i.device_id = o.device_id), 'harikson') = ?", (v, model)).fetchone()
            if n["bad"] >= 3 and n["bad"] * 3 >= n["good"] and conn.execute(
                    "UPDATE firmware_releases SET paused = 1 WHERE version = ? AND model = ? AND paused = 0", (v, model)).rowcount:
                stop = v
    return stop


# ---------- Audit log ----------
def add_audit(actor: str, action: str, detail: str = "", ip: str = "", ok: bool = True) -> None:
    with get_conn() as conn:
        conn.execute("INSERT INTO audit (at, actor, action, detail, ip, ok) VALUES (?, ?, ?, ?, ?, ?)",
                     (int(time.time()), actor[:254], action[:120], detail[:400], ip[:45], int(ok)))


def audit_log(q: str = "", limit: int = 200) -> list[dict]:
    like = f"%{q}%"
    with get_conn() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM audit WHERE actor LIKE ? OR action LIKE ? OR detail LIKE ? ORDER BY id DESC LIMIT ?",
                                              (like, like, like, limit))]


def purge_ops() -> None:
    """Daily: security log one year (with its IP addresses), AI usage two years."""
    with get_conn() as conn:
        conn.execute("DELETE FROM audit WHERE at < ?", (int(time.time()) - 365 * 86400,))
        conn.execute("DELETE FROM ai_usage WHERE day < date('now', '-2 years')")


# ---------- AI usage ----------
def add_usage(tenant_id: str, model: str, units_in: float, units_out: float = 0, error: bool = False) -> None:
    with get_conn() as conn:
        conn.execute("INSERT INTO ai_usage (day, tenant_id, model, calls, errors, units_in, units_out) VALUES (date('now', '+330 minutes'), ?, ?, 1, ?, ?, ?) "
                     "ON CONFLICT(day, tenant_id, model) DO UPDATE SET calls = calls + 1, errors = errors + excluded.errors, "
                     "units_in = units_in + excluded.units_in, units_out = units_out + excluded.units_out",
                     (tenant_id, model, int(error), units_in, units_out))


def ai_usage(days: int) -> list[dict]:
    with get_conn() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT u.tenant_id, t.email, u.model, SUM(calls) AS calls, SUM(errors) AS errors, SUM(units_in) AS units_in, SUM(units_out) AS units_out "
            "FROM ai_usage u LEFT JOIN tenants t ON t.tenant_id = u.tenant_id WHERE day > date('now', '+330 minutes', ?) GROUP BY u.tenant_id, u.model",
            (f"-{int(days)} days",))]


# ---------- Support tickets (help, returns, reports, appeals) ----------
TICKETS_OPEN_MAX = 10


def add_ticket(tenant_id: str, category: str, subject: str, text: str, **about) -> int:
    """0 = too many open ones."""
    now = int(time.time())
    with get_conn() as conn:
        if conn.execute("SELECT COUNT(*) FROM tickets WHERE tenant_id = ? AND status != 'closed'", (tenant_id,)).fetchone()[0] >= TICKETS_OPEN_MAX:
            return 0
        tid = conn.execute("INSERT INTO tickets (tenant_id, category, subject, device_id, rma_status, about_tenant, circle_id, item_id, created_at, updated_at) "
                           "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                           (tenant_id, category, subject, about.get("device_id", ""), "requested" if category == "return" else "",
                            about.get("about_tenant", ""), about.get("circle_id", ""), about.get("item_id", 0), now, now)).lastrowid
        conn.execute("INSERT INTO ticket_messages (ticket_id, text, at) VALUES (?, ?, ?)", (tid, text, now))
        return tid


def tickets(tenant_id: str = "", open_only: bool = False, ticket_id: int = 0) -> list[dict]:
    """tenant_id "" = all of them (support). Newest activity first, with the conversation."""
    with get_conn() as conn:
        rows = [dict(r) for r in conn.execute(
            "SELECT k.*, t.email, t.owner_name, a.email AS about_email, c.name AS circle_name, c.suspended AS circle_suspended, a.suspended AS about_suspended "
            "FROM tickets k JOIN tenants t ON t.tenant_id = k.tenant_id LEFT JOIN tenants a ON a.tenant_id = k.about_tenant "
            "LEFT JOIN circles c ON c.id = k.circle_id WHERE (? = '' OR k.tenant_id = ?) AND (? = 0 OR k.id = ?) AND (? = 0 OR k.status != 'closed') "
            "ORDER BY k.updated_at DESC, k.id DESC LIMIT 200", (tenant_id, tenant_id, ticket_id, ticket_id, int(open_only)))]
        for r in rows:
            r["messages"] = [dict(m) for m in conn.execute("SELECT from_support, text, at FROM ticket_messages WHERE ticket_id = ? ORDER BY id", (r["id"],))]
            if tenant_id:  # the customer does not get account ids or the other person's email
                for k in ("about_tenant", "about_email", "about_suspended", "circle_suspended", "email"):
                    r.pop(k)
    return rows


def ticket_reply(ticket_id: int, text: str, from_support: bool) -> None:
    now = int(time.time())
    with get_conn() as conn:
        conn.execute("INSERT INTO ticket_messages (ticket_id, from_support, text, at) VALUES (?, ?, ?, ?)", (ticket_id, int(from_support), text, now))
        conn.execute("UPDATE tickets SET status = ?, updated_at = ? WHERE id = ?", ("answered" if from_support else "open", now, ticket_id))


def update_ticket(ticket_id: int, **fields) -> None:
    f = {k: v for k, v in fields.items() if k in ("status", "rma_status", "replacement_id") and v is not None}
    with get_conn() as conn:
        for k, v in f.items():
            conn.execute(f"UPDATE tickets SET {k} = ?, updated_at = ? WHERE id = ?", (v, int(time.time()), ticket_id))


def replace_robot(old: str, new: str) -> str:
    """Return finished with another unit: the old one is blocked, the new one keeps its warranty dates. "" or why not."""
    with get_conn() as conn:
        a = conn.execute("SELECT * FROM device_inventory WHERE device_id = ?", (old,)).fetchone()
        b = conn.execute("SELECT * FROM device_inventory WHERE device_id = ?", (new,)).fetchone()
        if not a or not b or old == new:
            return "The replacement must be another robot from the inventory"
        if b["lost"] or b["activated_at"] or conn.execute("SELECT 1 FROM devices WHERE device_id = ?", (new,)).fetchone():
            return "That robot is blocked or already in use"
        conn.execute("UPDATE device_inventory SET activated_at = ?, warranty_until = ? WHERE device_id = ?", (a["activated_at"], a["warranty_until"], new))
        conn.execute("UPDATE device_inventory SET lost = 1, pair_code = '' WHERE device_id = ?", (old,))
        log_event(conn, old, "replaced", f"by {new}")
        log_event(conn, new, "replacement", f"for {old}")
    return ""


def inventory(device_id: str) -> dict | None:
    with get_conn() as conn:
        r = conn.execute("SELECT device_id, lost, activated_at, warranty_until FROM device_inventory WHERE device_id = ?", (device_id,)).fetchone()
    return dict(r) if r else None


# ---------- Moderation ----------
def suspend(table: str, key: str, on: bool) -> bool:
    col = {"circles": "id", "tenants": "tenant_id"}[table]
    with get_conn() as conn:
        return conn.execute(f"UPDATE {table} SET suspended = ? WHERE {col} = ?", (int(on), key)).rowcount == 1


def circle_owner(circle_id: str) -> str:
    with get_conn() as conn:
        r = conn.execute("SELECT tenant_id FROM circle_members WHERE circle_id = ? AND role = 'owner'", (circle_id,)).fetchone()
    return r["tenant_id"] if r else ""


def circle_suspended(circle_id: str) -> bool:
    with get_conn() as conn:
        return bool(conn.execute("SELECT 1 FROM circles WHERE id = ? AND suspended = 1", (circle_id,)).fetchone())


# ---------- Announcements ----------
def announcements(active_only: bool = True) -> list[dict]:
    with get_conn() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM announcements WHERE active >= ? ORDER BY id DESC LIMIT 50", (int(active_only),))]


def save_announcement(aid: int, kind: str, title: str, text: str, active: bool) -> int:
    now = int(time.time())
    with get_conn() as conn:
        if aid:
            return aid if conn.execute("UPDATE announcements SET kind = ?, title = ?, text = ?, active = ?, updated_at = ? WHERE id = ?",
                                       (kind, title, text, int(active), now, aid)).rowcount else 0
        return conn.execute("INSERT INTO announcements (kind, title, text, active, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                            (kind, title, text, int(active), now, now)).lastrowid


# ---------- Buy now queue ----------
def add_lead(name: str, phone: str, city: str) -> tuple[int, bool]:
    """(place in the queue, is new). The same phone keeps its first place and details."""
    with get_conn() as conn:
        new = conn.execute("INSERT OR IGNORE INTO leads (phone, name, city, created_at) VALUES (?, ?, ?, ?)",
                           (phone, name, city, int(time.time()))).rowcount == 1
        return conn.execute("SELECT COUNT(*) FROM leads WHERE id <= (SELECT id FROM leads WHERE phone = ?)", (phone,)).fetchone()[0], new


def leads() -> list[dict]:
    with get_conn() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM leads ORDER BY id")]


def set_lead(lead_id: int, status: str) -> bool:
    with get_conn() as conn:
        return conn.execute("UPDATE leads SET status = ? WHERE id = ?", (status, lead_id)).rowcount == 1


def delete_lead(lead_id: int) -> bool:
    with get_conn() as conn:
        return conn.execute("DELETE FROM leads WHERE id = ?", (lead_id,)).rowcount == 1


# ---------- Phone notifications ----------
def add_push_sub(tenant_id: str, endpoint: str, p256dh: str, auth: str) -> None:
    """A browser belongs to whoever signed in on it last. At most 10 per account."""
    with get_conn() as conn:
        conn.execute("INSERT OR REPLACE INTO push_subs (endpoint, tenant_id, p256dh, auth, created_at) VALUES (?, ?, ?, ?, ?)",
                     (endpoint, tenant_id, p256dh, auth, int(time.time())))
        conn.execute("DELETE FROM push_subs WHERE tenant_id = ? AND endpoint NOT IN (SELECT endpoint FROM push_subs WHERE tenant_id = ? "
                     "ORDER BY created_at DESC, rowid DESC LIMIT 10)", (tenant_id, tenant_id))


def drop_push_sub(endpoint: str, tenant_id: str = "") -> None:
    with get_conn() as conn:
        conn.execute("DELETE FROM push_subs WHERE endpoint = ? AND (? = '' OR tenant_id = ?)", (endpoint, tenant_id, tenant_id))


def push_subs(tenant_id: str | None = None) -> list[dict]:
    with get_conn() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM push_subs WHERE ? IS NULL OR tenant_id = ?", (tenant_id, tenant_id))]


def take_unpushed() -> list[dict]:
    """Messages that became due since the last look (a scheduled one counts from its delivery time). Each is returned once."""
    with get_conn() as conn:
        rows = [dict(r) for r in conn.execute("SELECT id, to_tenant, from_tenant, from_name, text, urgent, heard FROM messages "
                                              "WHERE pushed = 0 AND deliver_at <= ? ORDER BY id LIMIT 200", (int(time.time()),))]
        conn.executemany("UPDATE messages SET pushed = 1 WHERE id = ?", [(r["id"],) for r in rows])
    return [r for r in rows if r["from_tenant"] != r["to_tenant"] and not r["heard"]]


def set_diagnostics(tenant_id: str, device_id: str, until: int) -> None:
    with get_conn() as conn:
        conn.execute("UPDATE devices SET diag_until = ? WHERE device_id = ? AND tenant_id = ?", (until, device_id, tenant_id))
        log_event(conn, device_id, "diagnostics", "shared with support" if until else "sharing stopped")


def diagnostics(device_id: str) -> dict | None:
    with get_conn() as conn:
        r = conn.execute("SELECT diag_until, rssi, heap, uptime, fw_version, last_seen, online FROM devices WHERE device_id = ?", (device_id,)).fetchone()
    return dict(r) if r else None


# ---------- Home members: several phones, one robot ----------
def membership(account_id: str) -> dict | None:
    """The home this account joined (its profile there), or None: it is its own home."""
    with get_conn() as conn:
        r = conn.execute("SELECT id, tenant_id, name, role, can_message, can_settings, quiet_start, quiet_end FROM profiles "
                         "WHERE account_id = ?", (account_id,)).fetchone()
    return dict(r) if r else None


def home_id(account_id: str) -> str:
    m = membership(account_id)
    return m["tenant_id"] if m else account_id


def new_home_invite(tenant_id: str, name: str, role: str) -> str:
    code = _invite_code()
    with get_conn() as conn:
        conn.execute("DELETE FROM home_invites WHERE expires < ? OR (tenant_id = ? AND name = ?)", (int(time.time()), tenant_id, name))
        conn.execute("INSERT INTO home_invites (code, tenant_id, name, role, expires) VALUES (?, ?, ?, ?, ?)",
                     (code, tenant_id, name, role, int(time.time()) + 7 * 86400))
    return code


def home_invite(code: str) -> dict | None:
    with get_conn() as conn:
        r = conn.execute("SELECT i.*, t.owner_name AS owner FROM home_invites i JOIN tenants t USING (tenant_id) WHERE code = ? AND expires > ?",
                         (code.strip().upper(), int(time.time()))).fetchone()
    return dict(r) if r else None


def join_home(account_id: str, code: str) -> str:
    """"" when joined, else the reason. The code works once.
    ponytail: one home per account; add a home switch when people ask for two"""
    inv = home_invite(code)
    if not inv:
        return "This invite is not valid any more. Ask for a new one."
    if inv["tenant_id"] == account_id:
        return "This is your own home."
    if membership(account_id):
        return "You are already in a home. Leave it first."
    if list_devices(account_id):
        return "You have a device of your own. Remove it first to join another home."
    with get_conn() as conn:
        if conn.execute("SELECT 1 FROM profiles WHERE account_id != '' AND tenant_id = ?", (account_id,)).fetchone():
            return "Other people are in your own home. Remove them first."
        if conn.execute("DELETE FROM home_invites WHERE code = ?", (inv["code"],)).rowcount != 1:
            return "This invite is not valid any more. Ask for a new one."
    pid, why = add_profile(inv["tenant_id"], inv["name"], inv["role"], secrets.token_hex(16))  # no spoken PIN until they set one
    if not pid:
        return why
    with get_conn() as conn:
        conn.execute("UPDATE profiles SET account_id = ? WHERE id = ?", (account_id, pid))
    return ""


# ---------- Products ----------
CAPS = ("talk", "alarms", "calls", "wave", "volume", "mic", "wake_name", "power", "timer", "level", "open")


def products() -> list[dict]:
    with get_conn() as conn:
        rows = [dict(r) for r in conn.execute("SELECT p.*, (SELECT COUNT(*) FROM device_inventory i WHERE i.model = p.model) AS made "
                                              "FROM products p ORDER BY created_at, model")]
    for r in rows:
        r["caps"], r["blocked"] = json.loads(r.pop("caps_json")), json.loads(r.pop("blocked_json"))
    return rows


def product(model: str) -> dict:
    ps = {p["model"]: p for p in products()}
    return ps.get(model) or ps["harikson"]


def save_product(model: str, name: str, kind: str, caps: list[str], default_name: str, blocked: list[str], photo: str) -> None:
    with get_conn() as conn:
        conn.execute("INSERT INTO products (model, name, kind, caps_json, default_name, blocked_json, photo, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?) "
                     "ON CONFLICT(model) DO UPDATE SET name = excluded.name, kind = excluded.kind, caps_json = excluded.caps_json, "
                     "default_name = excluded.default_name, blocked_json = excluded.blocked_json, photo = excluded.photo",
                     (model, name, kind, json.dumps(caps), default_name, json.dumps(blocked), photo, int(time.time())))


def delete_product(model: str) -> bool:
    """Only one that was never made and has no firmware."""
    with get_conn() as conn:
        return model != "harikson" and conn.execute(
            "DELETE FROM products WHERE model = ? AND NOT EXISTS (SELECT 1 FROM device_inventory WHERE model = ?) "
            "AND NOT EXISTS (SELECT 1 FROM firmware_releases WHERE model = ?)", (model, model, model)).rowcount == 1


def update_device(device_id: str, **fields) -> None:
    allowed = {k: v for k, v in fields.items() if k in ("name", "room", "wake") and v is not None}
    if allowed:
        with get_conn() as conn:
            conn.execute(f"UPDATE devices SET {', '.join(f'{k} = ?' for k in allowed)} WHERE device_id = ?", (*allowed.values(), device_id))


# ---------- Notifications list in the app ----------
def add_notification(tenant_id: str, title: str, body: str, url: str, urgent: bool) -> None:
    with get_conn() as conn:
        conn.execute("INSERT INTO notifications (tenant_id, title, body, url, urgent, at) SELECT ?, ?, ?, ?, ?, ? "
                     "WHERE EXISTS (SELECT 1 FROM tenants WHERE tenant_id = ?)",
                     (tenant_id, title[:80], body if len(body) <= 160 else body[:159].rsplit(" ", 1)[0] + "…", url, int(urgent), int(time.time()), tenant_id))
        conn.execute("DELETE FROM notifications WHERE tenant_id = ? AND id NOT IN (SELECT id FROM notifications WHERE tenant_id = ? "
                     "ORDER BY id DESC LIMIT 100)", (tenant_id, tenant_id))


def notifications(tenant_id: str) -> list[dict]:
    with get_conn() as conn:
        return [dict(r) for r in conn.execute("SELECT id, title, body, url, urgent, seen, at FROM notifications WHERE tenant_id = ? ORDER BY id DESC", (tenant_id,))]


def notifications_seen(tenant_id: str) -> None:
    with get_conn() as conn:
        conn.execute("UPDATE notifications SET seen = 1 WHERE tenant_id = ?", (tenant_id,))


# ---------- Goals ----------
GOALS_MAX = 3  # a day


def goals(account_id: str, since: str) -> list[dict]:
    with get_conn() as conn:
        return [dict(r) for r in conn.execute("SELECT id, day, text, status FROM goals WHERE tenant_id = ? AND day >= ? ORDER BY id", (account_id, since))]


def add_goal(account_id: str, day: str, text: str) -> int:
    """0 when the day is full or the goal is already there."""
    with get_conn() as conn:
        have = [r["text"].lower() for r in conn.execute("SELECT text FROM goals WHERE tenant_id = ? AND day = ?", (account_id, day))]
        if len(have) >= GOALS_MAX or text.lower() in have:
            return 0
        return conn.execute("INSERT INTO goals (tenant_id, day, text) VALUES (?, ?, ?)", (account_id, day, text)).lastrowid


def update_goal(account_id: str, goal_id: int, text: str | None = None, status: str | None = None) -> bool:
    with get_conn() as conn:
        return conn.execute("UPDATE goals SET text = COALESCE(?, text), status = COALESCE(?, status) WHERE id = ? AND tenant_id = ?",
                            (text, status, goal_id, account_id)).rowcount == 1


def delete_goal(account_id: str, goal_id: int) -> bool:
    with get_conn() as conn:
        return conn.execute("DELETE FROM goals WHERE id = ? AND tenant_id = ?", (goal_id, account_id)).rowcount == 1


def set_goals_private(account_id: str, on: bool) -> None:
    with get_conn() as conn:
        conn.execute("UPDATE tenants SET goals_private = ? WHERE tenant_id = ?", (int(on), account_id))


def goal_people(today: str, week_ago: str) -> list[dict]:
    """People who used goals in the last week: how many today, and how many are still open."""
    with get_conn() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT t.*, SUM(g.day = ?) AS today, SUM(g.day = ? AND g.status = '') AS open, COUNT(*) AS week, SUM(g.status = 'yes') AS week_done "
            "FROM goals g JOIN tenants t USING (tenant_id) WHERE g.day >= ? GROUP BY t.tenant_id", (today, today, week_ago))]


# ---------- Emergency help ----------
def emergency_contacts(tenant_id: str) -> list[dict]:
    with get_conn() as conn:
        return [dict(r) for r in conn.execute("SELECT id, name, account_id, phone FROM emergency_contacts WHERE tenant_id = ? ORDER BY id", (tenant_id,))]


def add_emergency_contact(tenant_id: str, name: str, account_id: str, phone: str) -> bool:
    with get_conn() as conn:
        return conn.execute("INSERT INTO emergency_contacts (tenant_id, name, account_id, phone) SELECT ?, ?, ?, ? "
                            "WHERE (SELECT COUNT(*) FROM emergency_contacts WHERE tenant_id = ?) < 5",
                            (tenant_id, name, account_id, phone, tenant_id)).rowcount == 1


def delete_emergency_contact(tenant_id: str, contact_id: int) -> bool:
    with get_conn() as conn:
        return conn.execute("DELETE FROM emergency_contacts WHERE id = ? AND tenant_id = ?", (contact_id, tenant_id)).rowcount == 1


def start_sos(tenant_id: str, by_name: str) -> dict:
    """The one that is already running, or a new one."""
    with get_conn() as conn:
        r = conn.execute("SELECT * FROM sos WHERE tenant_id = ? AND state = 'active'", (tenant_id,)).fetchone()
        if r:
            return dict(r)
        now = int(time.time())
        i = conn.execute("INSERT INTO sos (tenant_id, by_name, next_at, at) VALUES (?, ?, ?, ?)", (tenant_id, by_name, now, now)).lastrowid
        return dict(conn.execute("SELECT * FROM sos WHERE id = ?", (i,)).fetchone())


def last_sos(tenant_id: str, hours: int = 1) -> dict | None:
    with get_conn() as conn:
        r = conn.execute("SELECT * FROM sos WHERE tenant_id = ? AND at > ? ORDER BY id DESC LIMIT 1", (tenant_id, int(time.time()) - hours * 3600)).fetchone()
    return dict(r) if r else None


def get_sos(sos_id: int) -> dict | None:
    with get_conn() as conn:
        r = conn.execute("SELECT * FROM sos WHERE id = ?", (sos_id,)).fetchone()
    return dict(r) if r else None


def end_sos(sos_id: int, state: str, answered_by: str = "") -> bool:
    with get_conn() as conn:
        return conn.execute("UPDATE sos SET state = ?, answered_by = ? WHERE id = ? AND state = 'active'", (state, answered_by, sos_id)).rowcount == 1


def due_sos(now: int, wait: int) -> list[dict]:
    """Alerts whose next contact is due; each is returned once per step."""
    with get_conn() as conn:
        rows = [dict(r) for r in conn.execute("SELECT * FROM sos WHERE state = 'active' AND next_at <= ?", (now,))]
        conn.executemany("UPDATE sos SET step = step + 1, next_at = ? WHERE id = ?", [(now + wait, r["id"]) for r in rows])
    return rows


# ---------- Email check at sign-up ----------
def new_signup_code(email: str) -> str:
    """"" when one was sent in the last minute."""
    now, code = int(time.time()), f"{secrets.randbelow(10**6):06d}"
    with get_conn() as conn:
        conn.execute("DELETE FROM signup_codes WHERE expires < ?", (now,))
        r = conn.execute("SELECT created_at FROM signup_codes WHERE email = ?", (email,)).fetchone()
        if r and now - r["created_at"] < 60:
            return ""
        conn.execute("INSERT OR REPLACE INTO signup_codes (email, code_hash, expires, created_at) VALUES (?, ?, ?, ?)", (email, _sha(code), now + 900, now))
    return code


def use_signup_code(email: str, code: str) -> bool:
    with get_conn() as conn:
        r = conn.execute("SELECT * FROM signup_codes WHERE email = ? AND expires > ?", (email, int(time.time()))).fetchone()
        if not r or r["fails"] >= PAIR_MAX_FAILS:
            return False
        if not hmac.compare_digest(r["code_hash"], _sha(code.strip())):
            conn.execute("UPDATE signup_codes SET fails = fails + 1 WHERE email = ?", (email,))
            return False
        conn.execute("DELETE FROM signup_codes WHERE email = ?", (email,))
        return True
