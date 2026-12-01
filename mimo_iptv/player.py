"""基于 libVLC 的内嵌播放器（不依赖浏览器）。"""

from __future__ import annotations

import logging
import os
import threading
from typing import Callable, Optional

log = logging.getLogger("mimo_iptv.player")

# python-vlc 依赖 ProgramFiles 定位 libvlc.dll；必须在 import vlc 之前设置
os.environ.setdefault("ProgramFiles", r"C:\Program Files")
os.environ.setdefault("ProgramFiles(x86)", r"C:\Program Files (x86)")
os.environ.setdefault("ProgramW6432", r"C:\Program Files")

import vlc  # noqa: E402


def _ensure_vlc_loaded() -> tuple[object, str]:
    """确保 libvlc 可用，返回 (dll, plugin_path)。"""
    try:
        dll, plugin_path = vlc.find_lib()
    except Exception as e:
        raise RuntimeError(
            "找不到 libvlc.dll。请安装 VLC 3.x 到默认路径，"
            f"或设置 ProgramFiles。原始错误：{e}"
        ) from e
    if dll is None:
        raise RuntimeError(
            "libvlc.dll 加载失败。请安装 VLC 3.x 到 C:\\Program Files\\VideoLAN\\VLC"
        )
    # 同步到 vlc 模块全局，便于 Instance 使用
    if getattr(vlc, "dll", None) is None:
        vlc.dll = dll
    if getattr(vlc, "plugin_path", None) in (None, ""):
        vlc.plugin_path = plugin_path
    return dll, plugin_path or ""


def _make_instance(args: list[str]) -> object:
    """创建 VLC Instance；列表必须 * 展开，失败时逐级回退。"""
    _ensure_vlc_loaded()
    attempts: list[list[str]] = [list(args), ["--quiet", "--no-video-title-show"], []]
    last_err: Exception | None = None
    for a in attempts:
        try:
            # 关键：*unpack，不能把 list 当成单个 argv
            inst = vlc.Instance(*a) if a else vlc.Instance()
            if inst is not None:
                return inst
            log.warning("vlc.Instance returned None for args=%s", a)
        except Exception as e:
            last_err = e
            log.warning("vlc.Instance failed args=%s err=%s", a, e)
    raise RuntimeError(
        "无法创建 VLC Instance（libVLC 初始化失败）。"
        "请确认已安装 VLC 3.x 并位于 Program Files\\VideoLAN\\VLC。"
        + (f" 最后错误：{last_err}" if last_err else "")
    )


class VlcPlayer:
    """把视频画在 tkinter 容器的 HWND 上。"""

    def __init__(
        self,
        hwnd: int,
        *,
        network_caching: int = 1500,
        on_state: Optional[Callable[[str], None]] = None,
    ) -> None:
        self._hwnd = hwnd
        self._on_state = on_state
        self._lock = threading.RLock()
        self._current_url = ""
        self._network_caching = max(100, min(int(network_caching or 1500), 10000))

        vlc_args = [
            "--no-video-title-show",
            "--no-osd",
            "--quiet",
            f"--network-caching={self._network_caching}",
            "--http-reconnect",
            "--rtsp-tcp",
            f"--file-caching={self._network_caching}",
            "--no-stats",
        ]
        self._instance = _make_instance(vlc_args)
        self._player = self._instance.media_player_new()
        if self._player is None:
            raise RuntimeError("media_player_new 失败，VLC 运行库异常")
        if self._hwnd:
            self._player.set_hwnd(self._hwnd)
        em = self._player.event_manager()
        em.event_attach(vlc.EventType.MediaPlayerPlaying, self._evt_playing)
        em.event_attach(vlc.EventType.MediaPlayerPaused, self._evt_paused)
        em.event_attach(vlc.EventType.MediaPlayerStopped, self._evt_stopped)
        em.event_attach(vlc.EventType.MediaPlayerEncounteredError, self._evt_error)
        em.event_attach(vlc.EventType.MediaPlayerBuffering, self._evt_buffering)
        em.event_attach(vlc.EventType.MediaPlayerEndReached, self._evt_end)

    # ----- events -----
    def _emit(self, state: str) -> None:
        if self._on_state:
            try:
                self._on_state(state)
            except Exception:
                pass

    def _evt_playing(self, _e) -> None:
        self._emit("playing")

    def _evt_paused(self, _e) -> None:
        self._emit("paused")

    def _evt_stopped(self, _e) -> None:
        self._emit("stopped")

    def _evt_error(self, _e) -> None:
        self._emit("error")

    def _evt_buffering(self, _e) -> None:
        try:
            pct = int(_e.u.new_cache)
            if pct < 100:
                self._emit(f"buffering:{pct}")
            else:
                self._emit("playing")
        except Exception:
            self._emit("buffering")

    def _evt_end(self, _e) -> None:
        self._emit("ended")

    # ----- public API -----
    @property
    def url(self) -> str:
        return self._current_url

    @property
    def is_playing(self) -> bool:
        try:
            return bool(self._player.is_playing())
        except Exception:
            return False

    def play(self, url: str) -> None:
        if not url:
            return
        with self._lock:
            self._current_url = url
            media = self._instance.media_new_location(url)
            media.add_option(
                ":http-user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            )
            media.add_option(f":network-caching={self._network_caching}")
            media.add_option(":http-reconnect")
            self._player.set_media(media)
            self._player.play()
            self._emit("loading")

    def stop(self) -> None:
        with self._lock:
            try:
                self._player.stop()
            except Exception:
                pass
            self._emit("stopped")

    def pause(self) -> None:
        try:
            self._player.pause()
        except Exception:
            pass

    def resume(self) -> None:
        try:
            if not self.is_playing:
                self._player.play()
            else:
                st = self._player.get_state()
                if st == vlc.State.Paused:
                    self._player.pause()
        except Exception:
            pass

    def toggle_pause(self) -> None:
        try:
            self._player.pause()
        except Exception:
            pass

    def set_volume(self, volume: int) -> None:
        v = max(0, min(100, int(volume)))
        try:
            self._player.audio_set_volume(v)
        except Exception:
            pass

    def get_volume(self) -> int:
        try:
            return int(self._player.audio_get_volume())
        except Exception:
            return -1

    def set_mute(self, mute: bool) -> None:
        try:
            self._player.audio_set_mute(bool(mute))
        except Exception:
            pass

    def is_muted(self) -> bool:
        try:
            return bool(self._player.audio_get_mute())
        except Exception:
            return False

    def set_hwnd(self, hwnd: int) -> None:
        self._hwnd = hwnd
        try:
            if hwnd:
                self._player.set_hwnd(hwnd)
        except Exception:
            pass

    def release(self) -> None:
        try:
            self._player.stop()
        except Exception:
            pass
        try:
            self._player.set_media(None)
        except Exception:
            pass
