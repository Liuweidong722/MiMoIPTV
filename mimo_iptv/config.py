"""应用配置、路径与默认订阅源（来自附件）。支持源码运行与 PyInstaller 打包。"""

from __future__ import annotations

import json
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# 兼容 python-vlc 在部分环境缺少 ProgramFiles
os.environ.setdefault("ProgramFiles", r"C:\Program Files")
os.environ.setdefault("ProgramFiles(x86)", r"C:\Program Files (x86)")
os.environ.setdefault("ProgramW6432", r"C:\Program Files")


def _is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def _bundle_root() -> Path:
    """只读资源根：打包后为 _MEIPASS，源码为项目根。"""
    if _is_frozen():
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parent.parent


def _user_data_root() -> Path:
    """可写数据根：安装后放用户目录，避免 Program Files 无写权限。"""
    if _is_frozen():
        base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
        if base:
            return Path(base) / "MiMoIPTV"
    return Path(__file__).resolve().parent.parent / "data"


ROOT = _bundle_root()
# 源码模式：assets/data 在项目根；打包模式：assets 随包，data 在用户目录
if _is_frozen():
    ASSETS_DIR = ROOT / "assets"
    DATA_DIR = _user_data_root()
else:
    ASSETS_DIR = ROOT / "assets"
    DATA_DIR = ROOT / "data"

CACHE_DIR = DATA_DIR / "cache"
FAVORITES_PATH = DATA_DIR / "favorites.json"
SETTINGS_PATH = DATA_DIR / "settings.json"
LOG_PATH = DATA_DIR / "app.log"

for _d in (ASSETS_DIR, DATA_DIR, CACHE_DIR):
    try:
        _d.mkdir(parents=True, exist_ok=True)
    except Exception:
        pass


def resolve_local_m3u(filename: str) -> str:
    """按优先级查找本地 m3u：用户数据缓存 → 包内 assets → 项目 assets。"""
    candidates = [
        CACHE_DIR / filename,
        ASSETS_DIR / filename,
        ROOT / "assets" / filename,
        Path(__file__).resolve().parent.parent / "assets" / filename,
    ]
    for p in candidates:
        if p.exists():
            return str(p)
    # 返回默认期望路径（即使暂不存在）
    return str(ASSETS_DIR / filename)


@dataclass
class SubscriptionSource:
    """一条订阅源。"""

    id: str
    name: str
    kind: str = "local"  # local | remote
    location: str = ""
    enabled: bool = True
    note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "kind": self.kind,
            "location": self.location,
            "enabled": self.enabled,
            "note": self.note,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "SubscriptionSource":
        return cls(
            id=str(d.get("id") or d.get("name") or "src"),
            name=str(d.get("name") or d.get("id") or "未命名源"),
            kind=str(d.get("kind") or "local"),
            location=str(d.get("location") or ""),
            enabled=bool(d.get("enabled", True)),
            note=str(d.get("note") or ""),
        )


# 附件中的公开订阅链接 + 本地已缓存文件
DEFAULT_SOURCES: list[SubscriptionSource] = [
    SubscriptionSource(
        id="guovin",
        name="Guovin 默认总表",
        kind="local",
        location=resolve_local_m3u("guovin.m3u"),
        note="IPv4/IPv6 混合 · 附件推荐先试效果",
    ),
    SubscriptionSource(
        id="guovin_ipv4",
        name="Guovin 仅 IPv4",
        kind="local",
        location=resolve_local_m3u("guovin_ipv4.m3u"),
        note="无 IPv6 网络时用这份",
    ),
    SubscriptionSource(
        id="bestk",
        name="bestK 国内合集",
        kind="local",
        location=resolve_local_m3u("bestk.m3u"),
        note="央视 / 卫视分组",
    ),
    SubscriptionSource(
        id="iptv_org_cn",
        name="iptv-org 中国频道",
        kind="local",
        location=resolve_local_m3u("cn.m3u"),
        note="央视、卫视、地方台 · 附件 2026-10-30 实测",
    ),
    SubscriptionSource(
        id="guovin_remote",
        name="Guovin 远程订阅",
        kind="remote",
        location="https://raw.githubusercontent.com/Guovin/iptv-api/gd/output/result.m3u",
        note="CDN 备用：cdn.jsdelivr.net/gh/Guovin/iptv-api@gd/output/result.m3u",
    ),
    SubscriptionSource(
        id="guovin_remote_v4",
        name="Guovin 远程 · 仅 IPv4",
        kind="remote",
        location="https://raw.githubusercontent.com/Guovin/iptv-api/gd/output/ipv4/result.m3u",
        note="",
    ),
    SubscriptionSource(
        id="iptv_org_cn_remote",
        name="iptv-org CN 远程",
        kind="remote",
        location="https://iptv-org.github.io/iptv/countries/cn.m3u",
        note="",
    ),
    SubscriptionSource(
        id="bestk_remote",
        name="bestK 远程",
        kind="remote",
        location="https://raw.githubusercontent.com/bestK/iptv/main/iptv.m3u",
        note="",
    ),
    SubscriptionSource(
        id="iptv_org_global",
        name="iptv-org 全球总表",
        kind="remote",
        location="https://iptv-org.github.io/iptv/index.m3u",
        note="量大 · 不做本地测速筛选 · 可选",
        enabled=False,
    ),
]

# 与播放相关的默认设置
DEFAULT_SETTINGS: dict[str, Any] = {
    "volume": 80,
    "mute": False,
    "autoplay": True,
    "auto_refresh_on_start": False,
    "prefer_ipv4": True,
    "network_caching": 1500,
    "favorite_only": False,
    # 连通性检测：死链不进列表
    "hide_dead": True,
    "auto_probe": True,
    "probe_timeout": 3.0,
    "probe_workers": 24,
    "probe_max_wait_s": 75.0,
    "probe_ttl_minutes": 45,
    "source_deadline_s": 28.0,
    "last_source_ids": ["guovin", "bestk", "iptv_org_cn"],
    "window": {"w": 1280, "h": 800, "x": None, "y": None},
}


def load_settings() -> dict[str, Any]:
    if SETTINGS_PATH.exists():
        try:
            data = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
            merged = dict(DEFAULT_SETTINGS)
            merged.update(data)
            return merged
        except Exception:
            pass
    return dict(DEFAULT_SETTINGS)


def save_settings(settings: dict[str, Any]) -> None:
    try:
        SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
        SETTINGS_PATH.write_text(
            json.dumps(settings, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except Exception:
        pass


@dataclass
class AppConfig:
    settings: dict[str, Any] = field(default_factory=load_settings)
    sources: list[SubscriptionSource] = field(default_factory=list)

    @classmethod
    def load(cls) -> "AppConfig":
        settings = load_settings()
        sources: list[SubscriptionSource] = []
        if SETTINGS_PATH.exists():
            try:
                raw = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
                for item in raw.get("sources") or []:
                    sources.append(SubscriptionSource.from_dict(item))
            except Exception:
                sources = []
        if not sources:
            sources = list(DEFAULT_SOURCES)
        known = {s.id for s in sources}
        for s in DEFAULT_SOURCES:
            if s.id not in known:
                sources.append(s)
            else:
                # 刷新本地路径（打包后位置可能变化）
                existing = next(x for x in sources if x.id == s.id)
                if s.kind == "local" and existing.kind == "local":
                    resolved = resolve_local_m3u(Path(s.location).name)
                    if Path(resolved).exists():
                        existing.location = resolved
        return cls(settings=settings, sources=sources)

    def save(self) -> None:
        data = dict(self.settings)
        data["sources"] = [s.to_dict() for s in self.sources]
        save_settings(data)

    def enabled_sources(self) -> list[SubscriptionSource]:
        return [s for s in self.sources if s.enabled]
