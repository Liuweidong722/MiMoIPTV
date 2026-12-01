"""数据模型。"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(slots=True)
class Channel:
    id: str
    name: str
    url: str
    group: str = "未分组"
    logo: str = ""
    tvg_id: str = ""
    tvg_name: str = ""
    extra: dict[str, str] = field(default_factory=dict)
    source_id: str = ""
    source_name: str = ""
    index: int = 0

    @property
    def display_name(self) -> str:
        return self.name or self.tvg_name or self.url

    @property
    def short_group(self) -> str:
        g = self.group or "未分组"
        # 去掉常见 emoji 前缀，便于侧栏阅读
        for ch in ("📺", "📡", "☘️", "🏀", "🎬", "🪁", "💰", "🌐"):
            g = g.replace(ch, "")
        return g.strip() or "未分组"


@dataclass(slots=True)
class ChannelKey:
    """用于去重：同名多源保留，但同 URL 只留一条。"""

    name: str
    url: str

    def __hash__(self) -> int:
        return hash((self.name.strip().lower(), self.url.strip()))


def normalize_channel_name(name: str) -> str:
    """去掉画质后缀，便于搜索/归并显示，但不改原始字段。"""
    n = (name or "").strip()
    for suffix in (
        " (4K)",
        " (1080p)",
        " (720p)",
        " (576p)",
        " (540p)",
        " (480p)",
        " HD",
        " FHD",
        " UHD",
    ):
        if n.endswith(suffix):
            n = n[: -len(suffix)].strip()
    return n
