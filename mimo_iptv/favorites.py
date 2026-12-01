"""收藏夹持久化。"""

from __future__ import annotations

import json
from pathlib import Path

from .config import FAVORITES_PATH


class Favorites:
    def __init__(self, path: Path = FAVORITES_PATH) -> None:
        self.path = path
        self._items: dict[str, dict] = {}
        self._load()

    def _load(self) -> None:
        if not self.path.exists():
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                self._items = data
            elif isinstance(data, list):
                self._items = {str(i.get("id")): i for i in data if isinstance(i, dict) and i.get("id")}
        except Exception:
            self._items = {}

    def _save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(
                json.dumps(self._items, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except Exception:
            pass

    def ids(self) -> set[str]:
        return set(self._items.keys())

    def is_fav(self, channel_id: str) -> bool:
        return channel_id in self._items

    def toggle(self, channel_id: str, name: str = "", url: str = "", group: str = "") -> bool:
        """返回当前是否收藏。"""
        if channel_id in self._items:
            del self._items[channel_id]
            self._save()
            return False
        self._items[channel_id] = {
            "id": channel_id,
            "name": name,
            "url": url,
            "group": group,
        }
        self._save()
        return True

    def remove(self, channel_id: str) -> None:
        if channel_id in self._items:
            del self._items[channel_id]
            self._save()
