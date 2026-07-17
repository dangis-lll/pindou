from __future__ import annotations

import sqlite3
from pathlib import Path

from pindou.core.models import Inventory, InventoryItem


class AppRepository:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(self.path)
        self.connection.row_factory = sqlite3.Row
        self._migrate()

    def _migrate(self) -> None:
        self.connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS inventory (
                profile TEXT NOT NULL, color_id TEXT NOT NULL, quantity INTEGER NOT NULL DEFAULT 0,
                reserved INTEGER NOT NULL DEFAULT 0, pack_size INTEGER NOT NULL DEFAULT 1000,
                note TEXT NOT NULL DEFAULT '', PRIMARY KEY(profile, color_id)
            );
            CREATE TABLE IF NOT EXISTS inventory_profile (
                name TEXT PRIMARY KEY, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            INSERT OR IGNORE INTO inventory_profile(name) VALUES('工作室');
            CREATE TABLE IF NOT EXISTS recent_project (
                path TEXT PRIMARY KEY, opened_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            """
        )
        self.connection.commit()

    def load_inventory(self, profile: str = "工作室") -> Inventory:
        rows = self.connection.execute("SELECT * FROM inventory WHERE profile=?", (profile,)).fetchall()
        items = {
            row["color_id"]: InventoryItem(row["color_id"], row["quantity"], row["reserved"], row["pack_size"], row["note"])
            for row in rows
        }
        return Inventory(profile, items)

    def list_inventory_profiles(self) -> list[str]:
        rows = self.connection.execute("SELECT name FROM inventory_profile ORDER BY created_at, name").fetchall()
        return [str(row["name"]) for row in rows]

    def create_inventory_profile(self, name: str) -> Inventory:
        name = name.strip()
        if not name: raise ValueError("库存方案名称不能为空")
        with self.connection:
            self.connection.execute("INSERT OR IGNORE INTO inventory_profile(name) VALUES(?)", (name,))
        return self.load_inventory(name)

    def save_inventory(self, inventory: Inventory) -> None:
        with self.connection:
            self.connection.execute("INSERT OR IGNORE INTO inventory_profile(name) VALUES(?)", (inventory.name,))
            if inventory.items:
                placeholders = ",".join("?" for _ in inventory.items)
                self.connection.execute(
                    f"DELETE FROM inventory WHERE profile=? AND color_id NOT IN ({placeholders})",
                    (inventory.name, *inventory.items.keys()),
                )
            else:
                self.connection.execute("DELETE FROM inventory WHERE profile=?", (inventory.name,))
            for item in inventory.items.values():
                self.connection.execute(
                    """INSERT INTO inventory(profile,color_id,quantity,reserved,pack_size,note)
                    VALUES(?,?,?,?,?,?) ON CONFLICT(profile,color_id) DO UPDATE SET
                    quantity=excluded.quantity,reserved=excluded.reserved,
                    pack_size=excluded.pack_size,note=excluded.note""",
                    (inventory.name, item.color_id, item.quantity, item.reserved, item.pack_size, item.note),
                )

    def add_recent(self, path: str) -> None:
        with self.connection:
            self.connection.execute(
                "INSERT OR REPLACE INTO recent_project(path,opened_at) VALUES(?,CURRENT_TIMESTAMP)", (path,)
            )

    def list_recent(self, limit: int = 8) -> list[str]:
        rows = self.connection.execute(
            "SELECT path FROM recent_project ORDER BY opened_at DESC LIMIT ?", (limit,)
        ).fetchall()
        return [str(row["path"]) for row in rows]
