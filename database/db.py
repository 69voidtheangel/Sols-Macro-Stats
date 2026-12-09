from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def biome_key(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.casefold()).strip("_")


class Database:
    """Small synchronous SQLite wrapper; operations are short and local."""

    def __init__(self, path: str | Path, registry_path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.registry_path = Path(registry_path)
        self.connection = sqlite3.connect(self.path)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA journal_mode=WAL")
        self.connection.execute("PRAGMA foreign_keys=ON")
        self._create_schema()
        # Remove old detections and unknown-review records containing "ended".
        with self.connection:
            self.connection.execute(
                """DELETE FROM detections WHERE EXISTS (
                       SELECT 1 FROM processed_messages p
                       WHERE p.guild_id=detections.guild_id
                         AND p.channel_id=detections.channel_id
                         AND p.message_id=detections.message_id
                         AND instr(lower(p.embed_text), 'ended') > 0
                   )"""
            )
            self.connection.execute(
                "DELETE FROM unmatched_webhook_messages WHERE instr(lower(embed_text), 'ended') > 0"
            )
        self.seed_data = json.loads(self.registry_path.read_text(encoding="utf-8"))

    def _create_schema(self) -> None:
        self.connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS monitored_channels (
                guild_id INTEGER NOT NULL,
                channel_id INTEGER NOT NULL,
                added_by INTEGER NOT NULL,
                active INTEGER NOT NULL DEFAULT 1,
                added_at TEXT NOT NULL,
                PRIMARY KEY (guild_id, channel_id)
            );

            CREATE TABLE IF NOT EXISTS server_settings (
                guild_id INTEGER PRIMARY KEY,
                stats_channel_id INTEGER,
                stats_message_id INTEGER
            );

            CREATE TABLE IF NOT EXISTS channel_checkpoints (
                guild_id INTEGER NOT NULL,
                channel_id INTEGER NOT NULL,
                last_message_id INTEGER,
                PRIMARY KEY (guild_id, channel_id)
            );

            CREATE TABLE IF NOT EXISTS biomes (
                guild_id INTEGER NOT NULL,
                biome_key TEXT NOT NULL,
                name TEXT NOT NULL,
                category TEXT NOT NULL,
                aliases_json TEXT NOT NULL DEFAULT '[]',
                PRIMARY KEY (guild_id, biome_key)
            );

            CREATE TABLE IF NOT EXISTS processed_messages (
                guild_id INTEGER NOT NULL,
                channel_id INTEGER NOT NULL,
                message_id INTEGER NOT NULL,
                webhook_id INTEGER NOT NULL,
                processed_at TEXT NOT NULL,
                embed_text TEXT NOT NULL DEFAULT '',
                PRIMARY KEY (guild_id, channel_id, message_id)
            );

            CREATE TABLE IF NOT EXISTS detections (
                guild_id INTEGER NOT NULL,
                channel_id INTEGER NOT NULL,
                message_id INTEGER NOT NULL,
                biome_key TEXT NOT NULL,
                matched_alias TEXT NOT NULL,
                detected_at TEXT NOT NULL,
                PRIMARY KEY (guild_id, channel_id, message_id, biome_key)
            );

            CREATE TABLE IF NOT EXISTS unmatched_webhook_messages (
                guild_id INTEGER NOT NULL,
                channel_id INTEGER NOT NULL,
                message_id INTEGER NOT NULL,
                webhook_id INTEGER NOT NULL,
                embed_text TEXT NOT NULL,
                last_seen_at TEXT NOT NULL,
                PRIMARY KEY (guild_id, channel_id, message_id)
            );

            CREATE TABLE IF NOT EXISTS biome_overrides (
                guild_id INTEGER NOT NULL,
                biome_key TEXT NOT NULL,
                override_count INTEGER NOT NULL,
                reason TEXT NOT NULL,
                updated_by INTEGER NOT NULL,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (guild_id, biome_key)
            );

            CREATE TABLE IF NOT EXISTS override_audit (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id INTEGER NOT NULL,
                biome_key TEXT NOT NULL,
                old_count INTEGER,
                new_count INTEGER NOT NULL,
                reason TEXT NOT NULL,
                changed_by INTEGER NOT NULL,
                changed_at TEXT NOT NULL
            );
            """
        )
        self.connection.commit()

    def seed_guild(self, guild_id: int) -> None:
        """Insert the shipped registry for a guild without overwriting edits."""
        with self.connection:
            for item in self.seed_data.get("biomes", []):
                key = biome_key(item["name"])
                self.connection.execute(
                    """INSERT OR IGNORE INTO biomes
                       (guild_id, biome_key, name, category, aliases_json)
                       VALUES (?, ?, ?, ?, ?)""",
                    (
                        guild_id,
                        key,
                        item["name"],
                        item.get("category", "Regular"),
                        json.dumps(item.get("aliases", []), ensure_ascii=False),
                    ),
                )
                # Keep category labels for bundled biomes in sync after registry updates
                # (for example Event -> Limited/Collaboration), without overwriting aliases.
                self.connection.execute(
                    """UPDATE biomes SET category=?
                       WHERE guild_id=? AND biome_key=? AND name=? AND category<>?""",
                    (item.get("category", "Regular"), guild_id, key, item["name"], item.get("category", "Regular")),
                )
            self.connection.execute(
                "INSERT OR IGNORE INTO server_settings (guild_id) VALUES (?)",
                (guild_id,),
            )

    def add_channel(
        self, guild_id: int, channel_id: int, added_by: int, initial_checkpoint: int | None
    ) -> None:
        with self.connection:
            self.connection.execute(
                """INSERT INTO monitored_channels
                   (guild_id, channel_id, added_by, active, added_at)
                   VALUES (?, ?, ?, 1, ?)
                   ON CONFLICT(guild_id, channel_id) DO UPDATE SET active=1""",
                (guild_id, channel_id, added_by, utc_now()),
            )
            # On first addition, start at the current end of the channel. Re-adding
            # a previously monitored channel preserves its old checkpoint.
            self.connection.execute(
                """INSERT OR IGNORE INTO channel_checkpoints
                   (guild_id, channel_id, last_message_id) VALUES (?, ?, ?)""",
                (guild_id, channel_id, initial_checkpoint),
            )

    def get_checkpoint(self, guild_id: int, channel_id: int) -> int | None:
        row = self.connection.execute(
            "SELECT last_message_id FROM channel_checkpoints WHERE guild_id=? AND channel_id=?",
            (guild_id, channel_id),
        ).fetchone()
        return int(row["last_message_id"]) if row and row["last_message_id"] is not None else None

    def set_checkpoint(self, guild_id: int, channel_id: int, message_id: int) -> None:
        with self.connection:
            self.connection.execute(
                """INSERT INTO channel_checkpoints (guild_id, channel_id, last_message_id)
                   VALUES (?, ?, ?)
                   ON CONFLICT(guild_id, channel_id) DO UPDATE SET
                     last_message_id=MAX(COALESCE(channel_checkpoints.last_message_id, 0), excluded.last_message_id)""",
                (guild_id, channel_id, message_id),
            )

    def remove_channel(self, guild_id: int, channel_id: int) -> bool:
        with self.connection:
            cursor = self.connection.execute(
                "DELETE FROM monitored_channels WHERE guild_id=? AND channel_id=?",
                (guild_id, channel_id),
            )
            # Re-adding after a removal starts at the new current end, not at
            # the old checkpoint (which would import the period while removed).
            self.connection.execute(
                "DELETE FROM channel_checkpoints WHERE guild_id=? AND channel_id=?",
                (guild_id, channel_id),
            )
            return cursor.rowcount > 0

    def list_channels(self, guild_id: int) -> list[sqlite3.Row]:
        return list(
            self.connection.execute(
                """SELECT channel_id, active, added_at FROM monitored_channels
                   WHERE guild_id=? ORDER BY added_at""",
                (guild_id,),
            )
        )

    def is_monitored(self, guild_id: int, channel_id: int) -> bool:
        row = self.connection.execute(
            """SELECT 1 FROM monitored_channels
               WHERE guild_id=? AND channel_id=? AND active=1""",
            (guild_id, channel_id),
        ).fetchone()
        return row is not None

    def get_stats_target(self, guild_id: int) -> tuple[int | None, int | None]:
        row = self.connection.execute(
            "SELECT stats_channel_id, stats_message_id FROM server_settings WHERE guild_id=?",
            (guild_id,),
        ).fetchone()
        if row is None:
            return None, None
        return row["stats_channel_id"], row["stats_message_id"]

    def set_stats_target(
        self, guild_id: int, channel_id: int, message_id: int | None
    ) -> None:
        with self.connection:
            self.connection.execute(
                """INSERT INTO server_settings (guild_id, stats_channel_id, stats_message_id)
                   VALUES (?, ?, ?)
                   ON CONFLICT(guild_id) DO UPDATE SET
                     stats_channel_id=excluded.stats_channel_id,
                     stats_message_id=excluded.stats_message_id""",
                (guild_id, channel_id, message_id),
            )

    def set_stats_message(self, guild_id: int, message_id: int) -> None:
        with self.connection:
            self.connection.execute(
                "UPDATE server_settings SET stats_message_id=? WHERE guild_id=?",
                (message_id, guild_id),
            )

    def get_biomes(self, guild_id: int) -> list[dict[str, Any]]:
        rows = self.connection.execute(
            "SELECT biome_key, name, category, aliases_json FROM biomes WHERE guild_id=? ORDER BY category, name",
            (guild_id,),
        )
        return [
            {
                "key": row["biome_key"],
                "name": row["name"],
                "category": row["category"],
                "aliases": json.loads(row["aliases_json"]),
            }
            for row in rows
        ]

    def register_biome(
        self, guild_id: int, name: str, category: str, aliases: list[str]
    ) -> bool:
        key = biome_key(name)
        if not key:
            raise ValueError("Biome name cannot be empty.")
        with self.connection:
            cursor = self.connection.execute(
                """INSERT OR IGNORE INTO biomes
                   (guild_id, biome_key, name, category, aliases_json)
                   VALUES (?, ?, ?, ?, ?)""",
                (guild_id, key, name.strip(), category, json.dumps(aliases, ensure_ascii=False)),
            )
            return cursor.rowcount > 0

    def find_biome(self, guild_id: int, name: str) -> dict[str, Any] | None:
        key = biome_key(name)
        row = self.connection.execute(
            "SELECT biome_key, name, category FROM biomes WHERE guild_id=? AND biome_key=?",
            (guild_id, key),
        ).fetchone()
        return dict(row) if row else None

    def add_biome_aliases(self, guild_id: int, name: str, aliases: list[str]) -> bool:
        key = biome_key(name)
        row = self.connection.execute(
            "SELECT aliases_json FROM biomes WHERE guild_id=? AND biome_key=?",
            (guild_id, key),
        ).fetchone()
        if row is None:
            return False
        existing = json.loads(row["aliases_json"])
        known = {item.casefold() for item in existing}
        merged = list(existing)
        for alias in aliases:
            clean = alias.strip()
            if clean and clean.casefold() not in known:
                merged.append(clean)
                known.add(clean.casefold())
        with self.connection:
            self.connection.execute(
                "UPDATE biomes SET aliases_json=? WHERE guild_id=? AND biome_key=?",
                (json.dumps(merged, ensure_ascii=False), guild_id, key),
            )
        return True

    def record_webhook_message(
        self,
        guild_id: int,
        channel_id: int,
        message_id: int,
        webhook_id: int,
        embed_text: str,
        matches: dict[str, str],
    ) -> None:
        """Replace this message's detections; safe to call again after an edit."""
        now = utc_now()
        with self.connection:
            self.connection.execute(
                """INSERT INTO processed_messages
                   (guild_id, channel_id, message_id, webhook_id, processed_at, embed_text)
                   VALUES (?, ?, ?, ?, ?, ?)
                   ON CONFLICT(guild_id, channel_id, message_id) DO UPDATE SET
                     webhook_id=excluded.webhook_id,
                     processed_at=excluded.processed_at,
                     embed_text=excluded.embed_text""",
                (guild_id, channel_id, message_id, webhook_id, now, embed_text[:6000]),
            )
            self.connection.execute(
                """DELETE FROM detections
                   WHERE guild_id=? AND channel_id=? AND message_id=?""",
                (guild_id, channel_id, message_id),
            )
            for key, alias in matches.items():
                self.connection.execute(
                    """INSERT INTO detections
                       (guild_id, channel_id, message_id, biome_key, matched_alias, detected_at)
                       VALUES (?, ?, ?, ?, ?, ?)""",
                    (guild_id, channel_id, message_id, key, alias, now),
                )

            if matches or not embed_text.strip() or "ended" in embed_text.casefold():
                self.connection.execute(
                    """DELETE FROM unmatched_webhook_messages
                       WHERE guild_id=? AND channel_id=? AND message_id=?""",
                    (guild_id, channel_id, message_id),
                )
            else:
                self.connection.execute(
                    """INSERT INTO unmatched_webhook_messages
                       (guild_id, channel_id, message_id, webhook_id, embed_text, last_seen_at)
                       VALUES (?, ?, ?, ?, ?, ?)
                       ON CONFLICT(guild_id, channel_id, message_id) DO UPDATE SET
                         embed_text=excluded.embed_text,
                         last_seen_at=excluded.last_seen_at""",
                    (guild_id, channel_id, message_id, webhook_id, embed_text[:6000], now),
                )

    def get_statistics(self, guild_id: int) -> list[dict[str, Any]]:
        rows = self.connection.execute(
            """SELECT b.biome_key, b.name, b.category,
                      COUNT(d.message_id) AS detected_count,
                      o.override_count, o.reason AS override_reason
               FROM biomes b
               LEFT JOIN detections d
                 ON d.guild_id=b.guild_id AND d.biome_key=b.biome_key
               LEFT JOIN biome_overrides o
                 ON o.guild_id=b.guild_id AND o.biome_key=b.biome_key
               WHERE b.guild_id=?
               GROUP BY b.guild_id, b.biome_key, b.name, b.category,
                        o.override_count, o.reason
               ORDER BY b.category, b.name""",
            (guild_id,),
        )
        result = []
        for row in rows:
            detected = int(row["detected_count"] or 0)
            override = row["override_count"]
            display = int(override) if override is not None else detected
            if detected > 0 or override is not None:
                result.append(
                    {
                        "key": row["biome_key"],
                        "name": row["name"],
                        "category": row["category"],
                        "detected_count": detected,
                        "display_count": display,
                        "is_overridden": override is not None,
                        "override_reason": row["override_reason"],
                    }
                )
        return result

    def set_override(
        self, guild_id: int, key: str, count: int, reason: str, changed_by: int
    ) -> int | None:
        old = self.connection.execute(
            "SELECT override_count FROM biome_overrides WHERE guild_id=? AND biome_key=?",
            (guild_id, key),
        ).fetchone()
        old_count = int(old["override_count"]) if old else None
        now = utc_now()
        with self.connection:
            self.connection.execute(
                """INSERT INTO biome_overrides
                   (guild_id, biome_key, override_count, reason, updated_by, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?)
                   ON CONFLICT(guild_id, biome_key) DO UPDATE SET
                     override_count=excluded.override_count,
                     reason=excluded.reason,
                     updated_by=excluded.updated_by,
                     updated_at=excluded.updated_at""",
                (guild_id, key, count, reason, changed_by, now),
            )
            self.connection.execute(
                """INSERT INTO override_audit
                   (guild_id, biome_key, old_count, new_count, reason, changed_by, changed_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (guild_id, key, old_count, count, reason, changed_by, now),
            )
        return old_count

    def clear_override(self, guild_id: int, key: str) -> bool:
        with self.connection:
            cursor = self.connection.execute(
                "DELETE FROM biome_overrides WHERE guild_id=? AND biome_key=?",
                (guild_id, key),
            )
            return cursor.rowcount > 0

    def get_unknown_messages(self, guild_id: int, limit: int = 5) -> list[sqlite3.Row]:
        return list(
            self.connection.execute(
                """SELECT channel_id, message_id, webhook_id, embed_text, last_seen_at
                   FROM unmatched_webhook_messages WHERE guild_id=?
                   ORDER BY last_seen_at DESC LIMIT ?""",
                (guild_id, limit),
            )
        )

    def get_all_unmatched_messages(self, guild_id: int) -> list[sqlite3.Row]:
        return list(
            self.connection.execute(
                """SELECT channel_id, message_id, webhook_id, embed_text, last_seen_at
                   FROM unmatched_webhook_messages WHERE guild_id=?
                   ORDER BY last_seen_at DESC""",
                (guild_id,)
            )
        )

    def get_all_processed_messages(self, guild_id: int) -> list[sqlite3.Row]:
        return list(
            self.connection.execute(
                """SELECT channel_id, message_id, webhook_id, embed_text
                   FROM processed_messages WHERE guild_id=? ORDER BY processed_at""",
                (guild_id,)
            )
        )

    def close(self) -> None:
        self.connection.close()
