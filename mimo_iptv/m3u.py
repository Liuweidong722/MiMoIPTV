"""M3U / M3U8 播放列表解析。"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Iterable

from .models import Channel

_ATTR_RE = re.compile(r'([A-Za-z0-9_-]+)="([^"]*)"')


def _parse_attrs(line: str) -> dict[str, str]:
    return {k.lower(): v for k, v in _ATTR_RE.findall(line)}


def parse_m3u_text(
    text: str,
    *,
    source_id: str = "",
    source_name: str = "",
) -> list[Channel]:
    channels: list[Channel] = []
    pending: dict | None = None
    idx = 0

    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#EXTINF"):
            attrs = _parse_attrs(line)
            # EXTINF:-1 attrs,DisplayName
            if "," in line:
                name_part = line[line.rfind(",") + 1 :].strip()
            else:
                name_part = attrs.get("tvg-name", "")
            pending = {
                "name": name_part or attrs.get("tvg-name", "") or "未知频道",
                "logo": attrs.get("tvg-logo", ""),
                "group": attrs.get("group-title", "") or "未分组",
                "tvg_id": attrs.get("tvg-id", ""),
                "tvg_name": attrs.get("tvg-name", ""),
                "extra": {
                    k: v
                    for k, v in attrs.items()
                    if k
                    not in {
                        "tvg-logo",
                        "group-title",
                        "tvg-id",
                        "tvg-name",
                    }
                },
            }
            continue
        if line.startswith("#"):
            # #EXTVLCOPT / #KODIPROP 等可并入 extra
            if pending is not None and "=" in line:
                body = line.lstrip("#")
                if body.startswith("EXTVLCOPT:") or body.startswith("KODIPROP:"):
                    kv = body.split(":", 1)
                    if len(kv) == 2 and "=" in kv[1]:
                        k, v = kv[1].split("=", 1)
                        pending["extra"][k.strip().lower()] = v.strip()
            continue

        # 普通行 = 流地址
        if pending is None:
            # 无 EXTINF 的裸 URL
            pending = {
                "name": line.split("/")[-1] or line,
                "logo": "",
                "group": "未分组",
                "tvg_id": "",
                "tvg_name": "",
                "extra": {},
            }
        if not (line.startswith("http://") or line.startswith("https://") or line.startswith("rtmp://") or line.startswith("rtsp://")):
            # 跳过明显不是地址的行
            pending = None
            continue

        idx += 1
        ch_id = f"{source_id}:{idx}"
        channels.append(
            Channel(
                id=ch_id,
                name=pending["name"],
                url=line,
                group=pending["group"],
                logo=pending["logo"],
                tvg_id=pending["tvg_id"],
                tvg_name=pending["tvg_name"],
                extra=dict(pending["extra"]),
                source_id=source_id,
                source_name=source_name,
                index=idx,
            )
        )
        pending = None

    return channels


def parse_m3u_file(
    path: str | Path,
    *,
    source_id: str = "",
    source_name: str = "",
) -> list[Channel]:
    p = Path(path)
    if not p.exists():
        return []
    # m3u 文件常见 UTF-8 / GBK
    data = p.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            text = data.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        text = data.decode("utf-8", errors="replace")
    return parse_m3u_text(text, source_id=source_id, source_name=source_name)


def dedupe_channels(channels: Iterable[Channel]) -> list[Channel]:
    """按 (名称, URL) 去重，保留先出现的。"""
    seen: set[tuple[str, str]] = set()
    out: list[Channel] = []
    for ch in channels:
        key = (ch.name.strip().lower(), ch.url.strip())
        if key in seen:
            continue
        seen.add(key)
        out.append(ch)
    return out


def group_channels(channels: Iterable[Channel]) -> dict[str, list[Channel]]:
    groups: dict[str, list[Channel]] = {}
    for ch in channels:
        groups.setdefault(ch.short_group, []).append(ch)
    # 组名排序：央视/卫视优先
    priority = ("央视频道", "央视", "卫视频道", "卫视", "体育", "电影", "新闻")
    def sort_key(name: str) -> tuple[int, str]:
        for i, p in enumerate(priority):
            if p in name:
                return (i, name)
        return (99, name)

    return {k: groups[k] for k in sorted(groups.keys(), key=sort_key)}
