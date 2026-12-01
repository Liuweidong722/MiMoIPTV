"""频道连通性检测：探测流地址是否可连，供列表过滤死链。

防卡死：
- 单 URL 硬截止（connect/read + 总时长）
- 批量 as_completed 分段等待，超时标记 failed 并继续
- 结果边测边回调，UI 可渐进过滤
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
from concurrent.futures import ThreadPoolExecutor, as_completed, wait, FIRST_COMPLETED
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable, Optional

from .config import DATA_DIR

log = logging.getLogger("mimo_iptv.probe")

PROBE_PATH = DATA_DIR / "probe_cache.json"
_CACHE_VERSION = 1

_UA = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept": "*/*",
    "Connection": "close",
}

try:
    import requests
except ImportError:  # pragma: no cover
    requests = None


@dataclass(slots=True)
class ProbeResult:
    ok: bool
    ms: int = 0
    status: int = 0
    checked_at: float = 0.0
    error: str = ""

    def to_dict(self) -> dict:
        return {
            "ok": self.ok,
            "ms": self.ms,
            "status": self.status,
            "checked_at": self.checked_at,
            "error": self.error,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "ProbeResult":
        return cls(
            ok=bool(d.get("ok")),
            ms=int(d.get("ms") or 0),
            status=int(d.get("status") or 0),
            checked_at=float(d.get("checked_at") or 0),
            error=str(d.get("error") or ""),
        )


def _url_key(url: str) -> str:
    return hashlib.sha1(url.strip().encode("utf-8", errors="ignore")).hexdigest()


class ProbeCache:
    """磁盘上的探测结果缓存（按 URL）。"""

    def __init__(self, path: Path = PROBE_PATH, ttl_seconds: float = 45 * 60) -> None:
        self.path = path
        self.ttl = ttl_seconds
        self._data: dict[str, dict] = {}
        self._load()

    def _load(self) -> None:
        if not self.path.exists():
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(raw, dict) and raw.get("version") == _CACHE_VERSION:
                results = raw.get("results") or {}
                if isinstance(results, dict):
                    self._data = results
        except Exception:
            self._data = {}

    def save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(
                json.dumps(
                    {"version": _CACHE_VERSION, "results": self._data},
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
        except Exception:
            pass

    def get(self, url: str, *, fresh_only: bool = False) -> Optional[ProbeResult]:
        key = _url_key(url)
        item = self._data.get(key)
        if not item:
            return None
        r = ProbeResult.from_dict(item)
        if fresh_only:
            return r
        if time.time() - r.checked_at > self.ttl:
            return None
        return r

    def put(self, url: str, result: ProbeResult) -> None:
        self._data[_url_key(url)] = result.to_dict()


def probe_url(url: str, *, timeout: float = 3.5) -> ProbeResult:
    """探测单个流地址。强制总截止，防止慢源拖死线程。"""
    if requests is None:
        return ProbeResult(ok=False, error="no-requests", checked_at=time.time())
    if not url or not url.startswith(("http://", "https://", "rtmp://", "rtsp://")):
        return ProbeResult(ok=False, error="bad-scheme", checked_at=time.time())
    if url.startswith(("rtmp://", "rtsp://")):
        return ProbeResult(ok=True, status=0, checked_at=time.time(), error="unprobed-scheme")

    # 单条硬上限：连接最多 2s，读间隔最多 timeout，总时长 timeout+1.5
    timeout = max(1.5, min(float(timeout), 8.0))
    connect_to = min(2.0, timeout)
    read_to = timeout
    hard_deadline = time.monotonic() + timeout + 1.5

    t0 = time.monotonic()
    try:
        headers = dict(_UA)
        headers["Range"] = "bytes=0-2047"
        with requests.get(
            url,
            headers=headers,
            timeout=(connect_to, read_to),
            stream=True,
            allow_redirects=True,
        ) as resp:
            if time.monotonic() > hard_deadline:
                return ProbeResult(
                    ok=False,
                    ms=int((time.monotonic() - t0) * 1000),
                    checked_at=time.time(),
                    error="deadline",
                )
            status = int(resp.status_code)
            if status >= 400:
                return ProbeResult(
                    ok=False,
                    ms=int((time.monotonic() - t0) * 1000),
                    status=status,
                    checked_at=time.time(),
                    error=f"http-{status}",
                )
            chunk = b""
            for part in resp.iter_content(2048):
                if time.monotonic() > hard_deadline:
                    break
                if part:
                    chunk += part
                    if len(chunk) >= 64:
                        break
            ms = int((time.monotonic() - t0) * 1000)
            if time.monotonic() > hard_deadline and not chunk:
                return ProbeResult(ok=False, ms=ms, checked_at=time.time(), error="deadline")
            if not chunk:
                return ProbeResult(ok=True, ms=ms, status=status, checked_at=time.time())
            head = chunk[:64].lstrip()
            if head.startswith(b"#EXTM3U") or head.startswith(b"#!MPD") or head.startswith(b"<?xml"):
                return ProbeResult(ok=True, ms=ms, status=status, checked_at=time.time())
            if (
                head[:3] in (b"\xff\xd8\xff", b"\x89PN", b"ID3")
                or head[:4] == b"\x00\x00\x00\x1c"
                or head[4:8] == b"ftyp"
            ):
                return ProbeResult(ok=True, ms=ms, status=status, checked_at=time.time())
            if 0x47 in chunk[:188] and (chunk[0] == 0x47 or b"\x47\x40" in chunk[:256]):
                return ProbeResult(ok=True, ms=ms, status=status, checked_at=time.time())
            low = chunk[:200].lower()
            if (
                low.startswith(b"<!doctype")
                or low.startswith(b"<html")
                or b"404" in low[:80]
                or b"not found" in low
            ):
                return ProbeResult(
                    ok=False, ms=ms, status=status, checked_at=time.time(), error="html-error"
                )
            if 200 <= status < 400:
                return ProbeResult(ok=True, ms=ms, status=status, checked_at=time.time())
            return ProbeResult(
                ok=False, ms=ms, status=status, checked_at=time.time(), error="unknown-body"
            )
    except Exception as e:
        ms = int((time.monotonic() - t0) * 1000)
        return ProbeResult(ok=False, ms=ms, checked_at=time.time(), error=type(e).__name__)


def probe_urls(
    urls: Iterable[str],
    *,
    timeout: float = 3.5,
    workers: int = 24,
    cache: Optional[ProbeCache] = None,
    force: bool = False,
    progress: Optional[Callable[[int, int], None]] = None,
    on_result: Optional[Callable[[str, ProbeResult], None]] = None,
    max_wait_s: float = 90.0,
) -> dict[str, ProbeResult]:
    """
    批量探测唯一 URL。
    - 单条有硬超时；整批最多等待 max_wait_s，超时未完成的记为 deadline 失败
    - 不会因个别卡死源导致调用方永久阻塞
    """
    unique: list[str] = []
    seen: set[str] = set()
    for u in urls:
        u = (u or "").strip()
        if not u or u in seen:
            continue
        seen.add(u)
        unique.append(u)

    results: dict[str, ProbeResult] = {}
    to_probe: list[str] = []
    for u in unique:
        if cache and not force:
            hit = cache.get(u)
            if hit is not None:
                results[u] = hit
                if on_result:
                    try:
                        on_result(u, hit)
                    except Exception:
                        pass
                continue
        to_probe.append(u)

    total_batch = len(results) + len(to_probe)
    done0 = len(results)
    if progress:
        try:
            progress(done0, total_batch)
        except Exception:
            pass

    if not to_probe:
        return results

    timeout = max(1.5, min(float(timeout), 8.0))
    workers = max(4, min(int(workers), 48))
    t_end = time.monotonic() + max(10.0, float(max_wait_s))
    completed = done0

    ex = ThreadPoolExecutor(max_workers=workers)
    try:
        futs = {ex.submit(probe_url, u, timeout=timeout): u for u in to_probe}
        pending = set(futs.keys())
        while pending:
            remaining = t_end - time.monotonic()
            if remaining <= 0:
                break
            finished, pending = wait(
                pending,
                timeout=min(0.5, remaining),
                return_when=FIRST_COMPLETED,
            )
            for fut in finished:
                u = futs[fut]
                try:
                    res = fut.result(timeout=0)
                    if not isinstance(res, ProbeResult):
                        res = ProbeResult(ok=False, error="bad-result", checked_at=time.time())
                except Exception as e:
                    res = ProbeResult(
                        ok=False, error=type(e).__name__, checked_at=time.time()
                    )
                url = u
                results[url] = res
                if cache:
                    cache.put(url, res)
                if on_result:
                    try:
                        on_result(url, res)
                    except Exception:
                        pass
                completed += 1
                if progress and (completed % 3 == 0 or completed == total_batch):
                    try:
                        progress(completed, total_batch)
                    except Exception:
                        pass

        # 超时未完成 → 标记失败（隐藏死链），绝不继续干等
        for fut in pending:
            u = futs[fut]
            try:
                fut.cancel()
            except Exception:
                pass
            res = ProbeResult(ok=False, checked_at=time.time(), error="batch-deadline")
            results[u] = res
            if cache:
                cache.put(u, res)
            if on_result:
                try:
                    on_result(u, res)
                except Exception:
                    pass
            completed += 1
        if progress:
            try:
                progress(completed, total_batch)
            except Exception:
                pass
    finally:
        ex.shutdown(wait=False, cancel_futures=True)
        if cache:
            cache.save()
    return results


def filter_alive_urls(
    urls: Iterable[str],
    results: dict[str, ProbeResult],
) -> tuple[list[str], list[str]]:
    alive: list[str] = []
    dead: list[str] = []
    for u in urls:
        r = results.get(u)
        if r is not None and r.ok:
            alive.append(u)
        else:
            dead.append(u)
    return alive, dead
