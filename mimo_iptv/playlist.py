"""订阅源加载：本地文件 + 远程拉取，合并去重。

设计要点：
- 远程必须 (connect, read) 分离超时，并限制下载体积与总时长
- 单源卡住不能拖死整体：load_all_sources 使用总截止时间
- 失败自动回退本地缓存 / assets，保证界面始终有数据可显示
"""

from __future__ import annotations

import concurrent.futures
import time
from pathlib import Path

from .config import AppConfig, CACHE_DIR, SubscriptionSource
from .m3u import dedupe_channels, parse_m3u_file, parse_m3u_text
from .models import Channel

try:
    import requests
except ImportError:  # pragma: no cover
    requests = None

_UA = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept": "*/*",
    "Connection": "close",
}

# 连接 4s / 读 8s；整体再套硬截止
_CONNECT_TIMEOUT = 4.0
_READ_TIMEOUT = 8.0
_MAX_M3U_BYTES = 4 * 1024 * 1024  # 4MB
_SOURCE_DEADLINE = 12.0  # 单源总时长
_ALL_DEADLINE = 28.0     # 全部源总时长（本地文件也计入，通常很快）


def _cache_path(source: SubscriptionSource) -> Path:
    safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in source.id)
    return CACHE_DIR / f"{safe}.m3u"


def _read_limited(resp, *, max_bytes: int, deadline: float) -> bytes:
    """带总截止时间的有限读取，避免慢速滴流卡死。"""
    chunks: list[bytes] = []
    total = 0
    for part in resp.iter_content(8192):
        if time.monotonic() > deadline:
            break
        if not part:
            continue
        chunks.append(part)
        total += len(part)
        if total >= max_bytes:
            break
    return b"".join(chunks)


def load_remote(
    source: SubscriptionSource,
    *,
    timeout: tuple[float, float] | float | None = None,
    force: bool = False,
) -> list[Channel]:
    if requests is None:
        return []
    url = source.location
    if timeout is None:
        to = (_CONNECT_TIMEOUT, _READ_TIMEOUT)
    elif isinstance(timeout, (int, float)):
        to = (min(_CONNECT_TIMEOUT, float(timeout)), float(timeout))
    else:
        to = timeout

    deadline = time.monotonic() + _SOURCE_DEADLINE
    try:
        req_url = url
        if force:
            sep = "&" if "?" in url else "?"
            req_url = f"{url}{sep}_t={int(time.time())}"
        with requests.get(
            req_url,
            headers=_UA,
            timeout=to,
            stream=True,
            allow_redirects=True,
        ) as resp:
            resp.raise_for_status()
            raw = _read_limited(
                resp,
                max_bytes=_MAX_M3U_BYTES,
                deadline=deadline,
            )
        text = raw.decode("utf-8-sig", errors="replace")
        if "#EXTM3U" not in text[:300] and "#EXTINF" not in text[:800]:
            # 疑似错误页 → 走缓存回退
            raise ValueError("not-m3u")
        try:
            _cache_path(source).write_text(text, encoding="utf-8")
        except Exception:
            pass
        return parse_m3u_text(text, source_id=source.id, source_name=source.name)
    except Exception:
        cache = _cache_path(source)
        if cache.exists():
            return parse_m3u_file(cache, source_id=source.id, source_name=source.name)
        return []


def load_local(source: SubscriptionSource) -> list[Channel]:
    path = Path(source.location)
    if path.exists():
        return parse_m3u_file(path, source_id=source.id, source_name=source.name)
    cache = _cache_path(source)
    if cache.exists():
        return parse_m3u_file(cache, source_id=source.id, source_name=source.name)
    return []


def load_source(source: SubscriptionSource, *, force: bool = False) -> list[Channel]:
    if source.kind == "remote":
        return load_remote(source, force=force)
    return load_local(source)


def load_all_sources(
    config: AppConfig,
    *,
    only_ids: list[str] | None = None,
    max_workers: int = 6,
    force: bool = False,
    deadline_s: float = _ALL_DEADLINE,
) -> tuple[list[Channel], dict[str, int]]:
    """并行加载已启用源；总超时后返回已完成部分，绝不无限等待。"""
    sources = config.enabled_sources()
    if only_ids is not None:
        by_id = {s.id: s for s in config.sources}
        sources = [by_id[i] for i in only_ids if i in by_id]

    stats: dict[str, int] = {}
    all_ch: list[Channel] = []

    if not sources:
        return [], stats

    # 本地源几乎瞬时；远程受 deadline 约束
    t_end = time.monotonic() + max(5.0, float(deadline_s))
    ex = concurrent.futures.ThreadPoolExecutor(max_workers=max_workers)
    try:
        futs = {ex.submit(load_source, s, force=force): s for s in sources}
        pending = set(futs.keys())
        while pending:
            remaining = t_end - time.monotonic()
            if remaining <= 0:
                break
            done, pending = concurrent.futures.wait(
                pending,
                timeout=min(1.0, remaining),
                return_when=concurrent.futures.FIRST_COMPLETED,
            )
            for fut in done:
                s = futs[fut]
                try:
                    chs = fut.result(timeout=0) or []
                except Exception:
                    chs = []
                stats[s.id] = len(chs)
                all_ch.extend(chs)
        # 超时未完成的源：尽量用本地缓存兜底，避免列表空
        for fut in pending:
            s = futs[fut]
            try:
                fut.cancel()
            except Exception:
                pass
            if s.id not in stats:
                try:
                    chs = load_local(s) if s.kind != "local" else load_source(s, force=False)
                except Exception:
                    chs = []
                # 远程超时时 load_local 会读 cache；local 重复读文件无妨
                if not chs and s.kind == "remote":
                    chs = load_local(s)
                stats[s.id] = len(chs)
                all_ch.extend(chs)
    finally:
        ex.shutdown(wait=False, cancel_futures=True)

    order = {s.id: i for i, s in enumerate(sources)}
    all_ch.sort(key=lambda c: (order.get(c.source_id, 999), c.index))
    merged = dedupe_channels(all_ch)
    return merged, stats


def refresh_sources(
    config: AppConfig,
    *,
    only_ids: list[str] | None = None,
) -> tuple[list[Channel], dict[str, int]]:
    return load_all_sources(config, only_ids=only_ids, force=True)


def local_asset_channels() -> list[Channel]:
    """直接扫 assets 目录，作为兜底。"""
    from .config import ASSETS_DIR

    chs: list[Channel] = []
    if not ASSETS_DIR.exists():
        return chs
    for p in sorted(ASSETS_DIR.glob("*.m3u")):
        chs.extend(parse_m3u_file(p, source_id=p.stem, source_name=p.stem))
    return dedupe_channels(chs)
