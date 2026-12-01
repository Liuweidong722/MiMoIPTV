"""主界面：自定义主题桌面网络电视。"""

from __future__ import annotations

import logging
import threading
import time
import tkinter as tk
from tkinter import messagebox, ttk
from typing import Optional

import customtkinter as ctk

from . import __app_name__, __version__
from .config import AppConfig, SubscriptionSource
from .favorites import Favorites
from .models import Channel, normalize_channel_name
from .player import VlcPlayer
from .playlist import load_all_sources
from .probe import ProbeCache, ProbeResult, probe_urls

log = logging.getLogger("mimo_iptv")

# 设计 tokens
BG = "#0B0F14"
PANEL = "#121820"
PANEL_2 = "#1A2230"
BORDER = "#243044"
TEXT = "#E8EEF7"
MUTED = "#8B9BB4"
ACCENT = "#3B82F6"
ACCENT_HOVER = "#2563EB"
LIVE = "#22C55E"
WARN = "#F59E0B"
DANGER = "#EF4444"
ROW_HOVER = "#1E293B"
ROW_ACTIVE = "#1D4ED8"


class App(ctk.CTk):
    def __init__(self) -> None:
        super().__init__()
        self.title(f"{__app_name__} v{__version__}")
        self.configure(fg_color=BG)
        self.minsize(1080, 680)

        self.config_obj = AppConfig.load()
        self.favorites = Favorites()
        self.channels: list[Channel] = []
        self.visible: list[Channel] = []
        self.current: Optional[Channel] = None
        self.player: Optional[VlcPlayer] = None
        self._vol_var = tk.IntVar(value=int(self.config_obj.settings.get("volume", 80)))
        self._mute_var = tk.BooleanVar(value=bool(self.config_obj.settings.get("mute", False)))
        self._search_var = tk.StringVar()
        self._group_var = tk.StringVar(value="全部")
        self._fav_only = tk.BooleanVar(value=bool(self.config_obj.settings.get("favorite_only", False)))
        self._status_var = tk.StringVar(value="就绪")
        self._ch_var = tk.StringVar(value="未选中频道")
        self._src_var = tk.StringVar(value="")
        self._loading = False
        self._probing = False
        self._probe_cache = ProbeCache(
            ttl_seconds=max(60, int(float(self.config_obj.settings.get("probe_ttl_minutes", 45)) * 60))
        )
        # url -> ProbeResult；None 表示尚未探测
        self._probe_results: dict[str, ProbeResult] = {}
        self._hide_dead = tk.BooleanVar(
            value=bool(self.config_obj.settings.get("hide_dead", True))
        )
        self._probe_progress_var = tk.StringVar(value="")

        geo = self.config_obj.settings.get("window") or {}
        w, h = int(geo.get("w") or 1280), int(geo.get("h") or 800)
        x, y = geo.get("x"), geo.get("y")
        if x is not None and y is not None:
            self.geometry(f"{w}x{h}+{int(x)}+{int(y)}")
        else:
            self.geometry(f"{w}x{h}")
            self.center_window(w, h)

        self._build_theme()
        self._build_ui()
        self.after(100, self._init_player)
        self.after(300, self._startup_load)

        self.protocol("WM_DELETE_WINDOW", self._on_close)

    # ---------- theme / layout ----------
    def _build_theme(self) -> None:
        ctk.set_appearance_mode("dark")
        try:
            ctk.set_default_color_theme("dark-blue")
        except Exception:
            ctk.set_default_color_theme("blue")
        self.option_add("*Font", ("Microsoft YaHei UI", 12))
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except Exception:
            pass
        # 节目列表：字号加大、行高加高，便于阅读
        style.configure(
            "Treeview",
            background=PANEL,
            fieldbackground=PANEL,
            foreground=TEXT,
            rowheight=40,
            borderwidth=0,
            font=("Microsoft YaHei UI", 14),
        )
        style.configure(
            "Treeview.Heading",
            background=PANEL_2,
            foreground=TEXT,
            font=("Microsoft YaHei UI", 13, "bold"),
            relief="flat",
        )
        style.map(
            "Treeview",
            background=[("selected", ROW_ACTIVE)],
            foreground=[("selected", "#FFFFFF")],
        )
        style.map(
            "Treeview.Heading",
            background=[("active", BORDER)],
        )
        style.configure("Vertical.TScrollbar", background=PANEL_2, troughcolor=BG, borderwidth=0)

    def center_window(self, w: int, h: int) -> None:
        self.update_idletasks()
        sw = self.winfo_screenwidth()
        sh = self.winfo_screenheight()
        x = max(0, (sw - w) // 2)
        y = max(0, (sh - h) // 3)
        self.geometry(f"{w}x{h}+{x}+{y}")

    def _build_ui(self) -> None:
        # 顶栏
        top = ctk.CTkFrame(self, fg_color=PANEL, height=56, corner_radius=0)
        top.pack(fill="x", side="top")
        top.pack_propagate(False)

        ctk.CTkLabel(
            top,
            text="◉  MiMo 网络电视",
            text_color=TEXT,
            font=ctk.CTkFont(family="Microsoft YaHei UI", size=17, weight="bold"),
        ).pack(side="left", padx=(16, 8))
        ctk.CTkLabel(
            top,
            text="桌面版 · 不依赖浏览器",
            text_color=MUTED,
            font=ctk.CTkFont(size=11),
        ).pack(side="left", padx=(0, 16))

        # 搜索
        self.search_entry = ctk.CTkEntry(
            top,
            textvariable=self._search_var,
            placeholder_text="搜索频道名 / 分组…",
            width=240,
            height=36,
            fg_color=PANEL_2,
            border_color=BORDER,
            text_color=TEXT,
            placeholder_text_color=MUTED,
            corner_radius=10,
        )
        self.search_entry.pack(side="right", padx=10)
        self.search_entry.bind("<KeyRelease>", lambda e: self._apply_filter())

        # 刷新源：重新拉取订阅 + 连通性检测
        self.refresh_btn = ctk.CTkButton(
            top,
            text="刷新源",
            width=88,
            height=36,
            fg_color=ACCENT,
            hover_color=ACCENT_HOVER,
            corner_radius=10,
            command=self._refresh_async,
        )
        self.refresh_btn.pack(side="right", padx=4)

        # 仅检测连通性（不重新下载 m3u）
        self.probe_btn = ctk.CTkButton(
            top,
            text="检测可用",
            width=96,
            height=36,
            fg_color=PANEL_2,
            hover_color=BORDER,
            text_color=TEXT,
            border_color=BORDER,
            border_width=1,
            corner_radius=10,
            command=self._probe_async,
        )
        self.probe_btn.pack(side="right", padx=4)

        ctk.CTkButton(
            top,
            text="订阅设置",
            width=96,
            height=36,
            fg_color=PANEL_2,
            hover_color=BORDER,
            text_color=TEXT,
            border_color=BORDER,
            border_width=1,
            corner_radius=10,
            command=self._open_sources_dialog,
        ).pack(side="right", padx=4)

        # 主体三栏
        body = ctk.CTkFrame(self, fg_color=BG, corner_radius=0)
        body.pack(fill="both", expand=True, side="top")

        # 左：分组
        left = ctk.CTkFrame(body, fg_color=PANEL, width=170, corner_radius=0)
        left.pack(fill="y", side="left")
        left.pack_propagate(False)
        ctk.CTkLabel(
            left,
            text="频道分组",
            text_color=MUTED,
            font=ctk.CTkFont(size=12, weight="bold"),
        ).pack(anchor="w", padx=14, pady=(14, 6))

        self.group_list = ctk.CTkScrollableFrame(
            left, fg_color=PANEL, width=150, scrollbar_button_color=BORDER
        )
        self.group_list.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        self._group_buttons: dict[str, ctk.CTkButton] = {}

        self.fav_btn = ctk.CTkButton(
            left,
            text="★ 仅看收藏",
            height=34,
            fg_color=PANEL_2 if not self._fav_only.get() else ACCENT,
            hover_color=BORDER,
            text_color=TEXT,
            corner_radius=8,
            command=self._toggle_fav_only,
        )
        self.fav_btn.pack(fill="x", padx=10, pady=(0, 4))

        # 只显示连通频道
        self.dead_sw = ctk.CTkSwitch(
            left,
            text="隐藏死链",
            onvalue=True,
            offvalue=False,
            progress_color=ACCENT,
            button_color=MUTED,
            button_hover_color=TEXT,
            text_color=TEXT,
            command=self._toggle_hide_dead,
        )
        self.dead_sw.set(self._hide_dead.get())
        self.dead_sw.pack(fill="x", padx=12, pady=(0, 12))

        # 中：播放器
        mid = ctk.CTkFrame(body, fg_color=BG, corner_radius=0)
        mid.pack(fill="both", expand=True, side="left")

        self.video_host = tk.Frame(mid, bg="#000000", highlightthickness=0)
        self.video_host.pack(fill="both", expand=True, padx=8, pady=(8, 4))
        self.video_host.update_idletasks()

        # 频道标题条
        title_bar = ctk.CTkFrame(mid, fg_color=PANEL, height=44, corner_radius=10)
        title_bar.pack(fill="x", padx=8, pady=4)
        title_bar.pack_propagate(False)
        self.live_dot = ctk.CTkLabel(title_bar, text="●", text_color=MUTED, width=20)
        self.live_dot.pack(side="left", padx=(12, 4))
        ctk.CTkLabel(
            title_bar,
            textvariable=self._ch_var,
            text_color=TEXT,
            font=ctk.CTkFont(size=14, weight="bold"),
            anchor="w",
        ).pack(side="left", fill="x", expand=True, padx=4)
        ctk.CTkLabel(
            title_bar,
            textvariable=self._src_var,
            text_color=MUTED,
            font=ctk.CTkFont(size=11),
            anchor="e",
        ).pack(side="right", padx=12)

        # 控制条
        ctrl = ctk.CTkFrame(mid, fg_color=PANEL, height=56, corner_radius=10)
        ctrl.pack(fill="x", padx=8, pady=(0, 8))
        ctrl.pack_propagate(False)

        self.play_btn = ctk.CTkButton(
            ctrl, text="▶", width=44, height=36, corner_radius=18,
            fg_color=ACCENT, hover_color=ACCENT_HOVER, command=self._toggle_play,
        )
        self.play_btn.pack(side="left", padx=(12, 6))

        self.stop_btn = ctk.CTkButton(
            ctrl, text="■", width=44, height=36, corner_radius=18,
            fg_color=PANEL_2, hover_color=BORDER, text_color=TEXT, command=self._stop,
        )
        self.stop_btn.pack(side="left", padx=4)

        self.prev_btn = ctk.CTkButton(
            ctrl, text="⏮", width=44, height=36, corner_radius=18,
            fg_color=PANEL_2, hover_color=BORDER, text_color=TEXT, command=lambda: self._step(-1),
        )
        self.prev_btn.pack(side="left", padx=4)

        self.next_btn = ctk.CTkButton(
            ctrl, text="⏭", width=44, height=36, corner_radius=18,
            fg_color=PANEL_2, hover_color=BORDER, text_color=TEXT, command=lambda: self._step(1),
        )
        self.next_btn.pack(side="left", padx=4)

        self.fav_star = ctk.CTkButton(
            ctrl, text="☆", width=44, height=36, corner_radius=18,
            fg_color=PANEL_2, hover_color=BORDER, text_color=TEXT, command=self._toggle_fav_current,
        )
        self.fav_star.pack(side="left", padx=(10, 4))

        self.mute_btn = ctk.CTkButton(
            ctrl, text="🔊", width=44, height=36, corner_radius=18,
            fg_color=PANEL_2, hover_color=BORDER, text_color=TEXT, command=self._toggle_mute,
        )
        self.mute_btn.pack(side="right", padx=(4, 12))

        self.vol_slider = ctk.CTkSlider(
            ctrl,
            from_=0,
            to=100,
            width=140,
            button_color=ACCENT,
            button_hover_color=ACCENT_HOVER,
            progress_color=ACCENT,
            fg_color=BORDER,
            command=self._on_volume,
        )
        self.vol_slider.set(int(self._vol_var.get()))
        self.vol_slider.pack(side="right", padx=6)

        self.fs_btn = ctk.CTkButton(
            ctrl, text="全屏", width=72, height=36, corner_radius=10,
            fg_color=PANEL_2, hover_color=BORDER, text_color=TEXT, command=self._toggle_fullscreen,
        )
        self.fs_btn.pack(side="right", padx=4)

        # 右：频道列表
        right = ctk.CTkFrame(body, fg_color=PANEL, width=320, corner_radius=0)
        right.pack(fill="y", side="right")
        right.pack_propagate(False)

        head = ctk.CTkFrame(right, fg_color=PANEL, height=40)
        head.pack(fill="x", padx=10, pady=(12, 4))
        self.count_label = ctk.CTkLabel(
            head, text="频道列表", text_color=MUTED, font=ctk.CTkFont(size=12, weight="bold")
        )
        self.count_label.pack(side="left")

        list_frame = ctk.CTkFrame(right, fg_color=PANEL)
        list_frame.pack(fill="both", expand=True, padx=8, pady=4)

        columns = ("name", "group")
        self.tree = ttk.Treeview(
            list_frame,
            columns=columns,
            show="headings",
            selectmode="browse",
        )
        self.tree.heading("name", text="频道")
        self.tree.heading("group", text="分组")
        self.tree.column("name", width=240, minwidth=160, anchor="w")
        self.tree.column("group", width=96, minwidth=72, anchor="center")

        vsb = ttk.Scrollbar(list_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")

        self.tree.bind("<<TreeviewSelect>>", self._on_select)
        self.tree.bind("<Double-1>", self._on_double)
        self.tree.bind("<Return>", self._on_double)
        self.tree.bind("<Button-3>", self._on_context)

        # 底栏状态
        bottom = ctk.CTkFrame(self, fg_color=PANEL, height=30, corner_radius=0)
        bottom.pack(fill="x", side="bottom")
        bottom.pack_propagate(False)
        ctk.CTkLabel(
            bottom,
            textvariable=self._status_var,
            text_color=MUTED,
            font=ctk.CTkFont(size=11),
            anchor="w",
        ).pack(side="left", padx=12, fill="x", expand=True)
        self.probe_label = ctk.CTkLabel(
            bottom,
            textvariable=self._probe_progress_var,
            text_color=WARN,
            font=ctk.CTkFont(size=11),
            anchor="e",
        )
        self.probe_label.pack(side="right", padx=8)
        ctk.CTkLabel(
            bottom,
            text="源仅供个人有权观看 · 请勿公开转发",
            text_color=MUTED,
            font=ctk.CTkFont(size=10),
            anchor="e",
        ).pack(side="right", padx=12)

        # 快捷键
        self.bind("<space>", lambda e: self._toggle_play())
        self.bind("<Left>", lambda e: self._step(-1))
        self.bind("<Right>", lambda e: self._step(1))
        self.bind("<f>", lambda e: self._toggle_fullscreen())
        self.bind("<m>", lambda e: self._toggle_mute())
        self.bind("<Escape>", lambda e: self._exit_fullscreen_if_needed())

    # ---------- player ----------
    def _init_player(self) -> None:
        try:
            self.video_host.update_idletasks()
            hwnd = self.video_host.winfo_id()
            caching = int(self.config_obj.settings.get("network_caching", 1500))
            self.player = VlcPlayer(
                hwnd,
                network_caching=caching,
                on_state=self._on_player_state,
            )
            self.player.set_volume(int(self._vol_var.get()))
            if self._mute_var.get():
                self.player.set_mute(True)
                self.mute_btn.configure(text="🔇")
            self._set_status("播放引擎就绪（VLC）")
        except Exception as e:
            log.exception("player init failed")
            self._set_status(f"播放引擎失败：{e}")
            messagebox.showerror(
                __app_name__,
                "无法初始化 VLC 播放引擎：\n"
                f"{e}\n\n"
                "请按以下顺序排查：\n"
                "1. 安装 VLC 3.x（默认路径 C:\\Program Files\\VideoLAN\\VLC）\n"
                "2. 确认存在 libvlc.dll\n"
                "3. 用仓库根目录的「启动电视.bat」启动\n"
                "4. 或执行：pip install -r requirements.txt 后 python main.py",
            )

    def _on_player_state(self, state: str) -> None:
        # 从 VLC 线程回到 UI 线程
        try:
            self.after(0, self._handle_state, state)
        except Exception:
            pass

    def _handle_state(self, state: str) -> None:
        if state == "playing":
            self.live_dot.configure(text_color=LIVE)
            self.play_btn.configure(text="⏸")
            name = self.current.display_name if self.current else ""
            self._set_status(f"正在播放：{name}")
        elif state == "loading":
            self.live_dot.configure(text_color=WARN)
            self._set_status("连接中…")
        elif state.startswith("buffering"):
            pct = state.split(":")[-1] if ":" in state else ""
            self.live_dot.configure(text_color=WARN)
            self._set_status(f"缓冲中 {pct}%")
        elif state == "paused":
            self.live_dot.configure(text_color=MUTED)
            self.play_btn.configure(text="▶")
            self._set_status("已暂停")
        elif state == "stopped":
            self.live_dot.configure(text_color=MUTED)
            self.play_btn.configure(text="▶")
            self._set_status("已停止")
        elif state == "error":
            self.live_dot.configure(text_color=DANGER)
            self._set_status("播放失败：源可能失效或地区受限")
            # 播放失败 → 标记死链并从列表移除（若开启隐藏）
            if self.current and self._hide_dead.get():
                self._probe_results[self.current.url] = ProbeResult(
                    ok=False, checked_at=time.time(), error="play-error"
                )
                try:
                    self._probe_cache.put(self.current.url, self._probe_results[self.current.url])
                    self._probe_cache.save()
                except Exception:
                    pass
                self._rebuild_groups()
                self._apply_filter()
                # 自动切下一条可用线路
                self.after(400, self._auto_next_line)
        elif state == "ended":
            self.live_dot.configure(text_color=MUTED)
            self._set_status("流结束，尝试下一个线路…")
            self._auto_next_line()

    def _auto_next_line(self) -> None:
        """同名频道的下一条可用 URL（跳过死链）。"""
        if not self.current:
            return
        name = normalize_channel_name(self.current.name)
        pool = [
            c for c in self.visible
            if normalize_channel_name(c.name) == name and c.id != self.current.id
        ]
        if not pool:
            pool = [
                c for c in self.channels
                if normalize_channel_name(c.name) == name
                and c.id != self.current.id
                and self._is_alive(c.url)
            ]
        if not pool:
            return
        # 优先仍标记为 ok 的线路
        ok = [c for c in pool if (self._probe_results.get(c.url) is None or self._probe_results[c.url].ok)]
        nxt = (ok or pool)[0]
        if nxt.id != self.current.id:
            self._play_channel(nxt, reason="自动切换线路")

    # ---------- data ----------
    def _startup_load(self) -> None:
        only = self.config_obj.settings.get("last_source_ids")
        preferred = None
        if isinstance(only, list) and only:
            preferred = only
        self._load_async(only_ids=preferred, probe=bool(self.config_obj.settings.get("auto_probe", True)))

    def _load_async(
        self,
        only_ids: list[str] | None = None,
        *,
        probe: bool = True,
        force_probe: bool = False,
        force_remote: bool = False,
    ) -> None:
        if self._loading:
            return
        self._loading = True
        self._set_status("正在加载订阅源…")
        self.configure(cursor="watch")
        if hasattr(self, "refresh_btn"):
            self.refresh_btn.configure(state="disabled")
        if hasattr(self, "probe_btn"):
            self.probe_btn.configure(state="disabled")

        def work():
            try:
                deadline = float(
                    self.config_obj.settings.get("source_deadline_s", 28.0) or 28.0
                )
                chs, stats = load_all_sources(
                    self.config_obj,
                    only_ids=only_ids,
                    force=force_remote,
                    deadline_s=max(8.0, min(deadline, 60.0)),
                )
                if not chs:
                    from .playlist import local_asset_channels
                    chs = local_asset_channels()
                    stats = {"local_fallback": len(chs)}
                return chs, stats, None
            except Exception as e:
                log.exception("load failed")
                return [], {}, e

        def runner():
            chs, stats, err = work()
            def apply():
                self._loading = False
                self.configure(cursor="")
                if hasattr(self, "refresh_btn"):
                    self.refresh_btn.configure(state="normal")
                if hasattr(self, "probe_btn"):
                    self.probe_btn.configure(state="normal")
                if err is not None:
                    self._set_status(f"加载失败：{err}")
                    return
                self.channels = chs
                # 载入磁盘缓存中的探测结果（未过期的）
                self._prime_probe_from_cache()
                loaded_ids = [sid for sid, n in stats.items() if n > 0]
                if loaded_ids:
                    self.config_obj.settings["last_source_ids"] = loaded_ids
                    self.config_obj.save()
                self._rebuild_groups()
                self._apply_filter()
                total = len(self.channels)
                src_n = len(stats)
                alive = sum(
                    1 for c in self.channels
                    if self._is_alive(c.url)
                )
                self._set_status(f"已加载 {src_n} 个源 · {total} 个频道 · 可用约 {alive}")
                if probe and bool(self.config_obj.settings.get("auto_probe", True)):
                    self._probe_async(force=force_probe)
            try:
                self.after(0, apply)
            except Exception:
                pass

        threading.Thread(target=runner, daemon=True).start()

    def _refresh_async(self) -> None:
        """重新拉取所有已启用源，并强制重测连通性。"""
        if self._loading or self._probing:
            self._set_status("正在刷新/检测中，请稍候…")
            return
        self._set_status("刷新订阅源…")
        ids = [s.id for s in self.config_obj.enabled_sources()]
        self._load_async(only_ids=ids, probe=True, force_probe=True, force_remote=True)

    def _probe_async(self, force: bool = False) -> None:
        """后台探测所有频道 URL 连通性；死链从列表隐藏。"""
        if self._probing:
            return
        if not self.channels:
            self._set_status("尚无频道，请先刷新源")
            return
        if self._loading:
            return

        self._probing = True
        if hasattr(self, "probe_btn"):
            self.probe_btn.configure(state="disabled")
        if hasattr(self, "refresh_btn"):
            self.refresh_btn.configure(state="disabled")

        urls = list({c.url for c in self.channels if c.url})
        timeout = float(self.config_obj.settings.get("probe_timeout", 3.0) or 3.0)
        timeout = max(1.5, min(timeout, 6.0))
        workers = int(self.config_obj.settings.get("probe_workers", 24) or 24)
        # 整批最长等待：卡死源不会拖住界面
        max_wait = float(self.config_obj.settings.get("probe_max_wait_s", 75.0) or 75.0)
        max_wait = max(20.0, min(max_wait, 180.0))
        cache = self._probe_cache
        # 保证缓存 TTL 与设置一致
        cache.ttl = max(60, int(float(self.config_obj.settings.get("probe_ttl_minutes", 45)) * 60))

        mode = "强制检测" if force else "检测可用"
        self._set_status(f"{mode}中：{len(urls)} 条唯一流…")
        self._probe_progress_var.set("0%")

        # 进度节流：在工作线程累计，UI 定时刷新
        progress_state = {"done": 0, "total": len(urls), "dirty": False}

        def on_progress(done: int, total: int) -> None:
            progress_state["done"] = done
            progress_state["total"] = max(total, 1)

        def on_result(url: str, res: ProbeResult) -> None:
            # 工作线程写入，UI 线程定期合并
            self._probe_results[url] = res
            progress_state["dirty"] = True

        def ui_tick():
            if not self._probing:
                return
            done = progress_state["done"]
            total = max(progress_state["total"], 1)
            pct = int(done * 100 / max(total, 1))
            self._probe_progress_var.set(f"检测 {done}/{total} · {pct}%")
            if progress_state.get("dirty"):
                progress_state["dirty"] = False
                # 节流重建列表，避免检测中界面卡顿
                self._apply_filter()
            self.after(1500, ui_tick)

        def runner():
            try:
                results = probe_urls(
                    urls,
                    timeout=timeout,
                    workers=workers,
                    cache=cache,
                    force=force,
                    progress=on_progress,
                    on_result=on_result,
                    max_wait_s=max_wait,
                )
                err = None
            except Exception as e:
                log.exception("probe failed")
                results, err = {}, e

            def apply():
                self._probing = False
                if hasattr(self, "probe_btn"):
                    self.probe_btn.configure(state="normal")
                if hasattr(self, "refresh_btn"):
                    self.refresh_btn.configure(state="normal")
                if err is not None:
                    self._probe_progress_var.set("")
                    self._set_status(f"检测失败：{err}")
                    return
                self._probe_results.update(results)
                try:
                    cache.save()
                except Exception:
                    pass
                self._rebuild_groups()
                self._apply_filter()
                visible_n = len(self.visible)
                total_n = len(self.channels)
                dead_n = sum(
                    1 for c in self.channels
                    if self._hide_dead.get() and not self._is_alive(c.url)
                )
                self._probe_progress_var.set("")
                self._set_status(
                    f"检测完成：列表显示 {visible_n} 个可用频道（已过滤 {dead_n} 条死链）"
                )
            try:
                self.after(0, apply)
            except Exception:
                pass

        threading.Thread(target=runner, daemon=True).start()
        self.after(400, ui_tick)

    def _prime_probe_from_cache(self) -> None:
        """启动时把未过期缓存灌进内存结果。"""
        self._probe_results = {}
        for c in self.channels:
            if not c.url:
                continue
            hit = self._probe_cache.get(c.url)
            if hit is not None:
                self._probe_results[c.url] = hit

    def _is_alive(self, url: str) -> bool:
        """
        判断频道是否展示：
        - hide_dead=False：全部展示
        - 有探测结果：ok 才展示
        - 无结果（未测）：先展示，等检测完成后剔除
        """
        if not self._hide_dead.get():
            return True
        r = self._probe_results.get(url)
        if r is None:
            return True  # 未知暂保留，检测后会剔除死链
        return bool(r.ok)

    def _toggle_hide_dead(self) -> None:
        self._hide_dead.set(bool(self.dead_sw.get()))
        self.config_obj.settings["hide_dead"] = bool(self._hide_dead.get())
        self.config_obj.save()
        self._apply_filter()
        if self._hide_dead.get():
            self._set_status("已开启：未连通频道不显示")
        else:
            self._set_status("已关闭：显示全部频道（含未检测/死链）")

    def _rebuild_groups(self) -> None:
        for w in self.group_list.winfo_children():
            w.destroy()
        self._group_buttons.clear()

        names = ["全部"]
        seen = set()
        # 分组只统计当前会展示的频道
        for ch in self.channels:
            if not self._is_alive(ch.url):
                continue
            g = ch.short_group
            if g not in seen:
                seen.add(g)
                names.append(g)
        priority = ("央视频道", "央视", "卫视频道", "卫视", "体育", "电影", "新闻")
        def key(n: str):
            if n == "全部":
                return (-1, "")
            for i, p in enumerate(priority):
                if p in n:
                    return (i, n)
            return (50, n)
        names = sorted(set(names), key=key)

        current = self._group_var.get()
        if current not in names:
            current = "全部"
            self._group_var.set("全部")

        for name in names:
            active = name == current
            btn = ctk.CTkButton(
                self.group_list,
                text=name,
                anchor="w",
                height=34,
                fg_color=ACCENT if active else "transparent",
                hover_color=BORDER if not active else ACCENT_HOVER,
                text_color=TEXT,
                corner_radius=8,
                command=lambda n=name: self._select_group(n),
            )
            btn.pack(fill="x", pady=2, padx=2)
            self._group_buttons[name] = btn

    def _select_group(self, name: str) -> None:
        self._group_var.set(name)
        for n, btn in self._group_buttons.items():
            btn.configure(
                fg_color=ACCENT if n == name else "transparent",
                hover_color=ACCENT_HOVER if n == name else BORDER,
            )
        self._apply_filter()

    def _toggle_fav_only(self) -> None:
        self._fav_only.set(not self._fav_only.get())
        self.config_obj.settings["favorite_only"] = self._fav_only.get()
        self.config_obj.save()
        if self._fav_only.get():
            self.fav_btn.configure(fg_color=ACCENT, text="★ 收藏中")
        else:
            self.fav_btn.configure(fg_color=PANEL_2, text="☆ 仅看收藏")
        self._apply_filter()

    def _apply_filter(self) -> None:
        q = self._search_var.get().strip().lower()
        g = self._group_var.get()
        fav_only = self._fav_only.get()
        fav_ids = self.favorites.ids()

        out: list[Channel] = []
        for ch in self.channels:
            # 死链 / 未连通：不进选择页
            if not self._is_alive(ch.url):
                continue
            if fav_only and ch.id not in fav_ids:
                continue
            if g and g != "全部" and ch.short_group != g:
                continue
            if q:
                hay = f"{ch.name} {ch.group} {ch.short_group} {ch.tvg_name}".lower()
                if q not in hay:
                    continue
            out.append(ch)

        self.visible = out
        self._fill_tree()
        if self._probing:
            self.count_label.configure(text=f"可用 · {len(out)}")
        else:
            self.count_label.configure(text=f"可用 · {len(out)}")

    def _fill_tree(self) -> None:
        self.tree.delete(*self.tree.get_children())
        limit = 600
        for i, ch in enumerate(self.visible):
            if i >= limit:
                break
            mark = "★ " if self.favorites.is_fav(ch.id) else ""
            # 连通状态点（缓存有结果时）
            r = self._probe_results.get(ch.url)
            if r is None:
                dot = ""
            elif r.ok:
                dot = "● "
            else:
                dot = ""
            self.tree.insert(
                "",
                "end",
                iid=ch.id,
                values=(f"{mark}{dot}{ch.name}", ch.short_group),
            )
        if len(self.visible) > limit:
            self._set_status(f"显示前 {limit} / {len(self.visible)} 条，请继续搜索缩小范围")

    # ---------- playback controls ----------
    def _play_channel(self, ch: Channel, *, reason: str = "") -> None:
        if not self.player:
            self._init_player()
        if not self.player:
            return
        self.current = ch
        self._ch_var.set(ch.display_name)
        self._src_var.set(ch.source_name or ch.source_id)
        self.live_dot.configure(text_color=WARN)
        self.play_btn.configure(text="⏸")
        self.fav_star.configure(text="★" if self.favorites.is_fav(ch.id) else "☆")
        prefix = f"{reason} · " if reason else ""
        self._set_status(f"{prefix}播放 {ch.display_name}")
        # 选中列表行
        try:
            if self.tree.exists(ch.id):
                self.tree.selection_set(ch.id)
                self.tree.see(ch.id)
        except Exception:
            pass
        self.player.play(ch.url)
        self.player.set_volume(int(self._vol_var.get()))
        if self._mute_var.get():
            self.player.set_mute(True)

    def _on_select(self, _event=None) -> None:
        sel = self.tree.selection()
        if not sel:
            return
        cid = sel[0]
        # 双击才播；单击仅同步信息
        ch = next((c for c in self.visible if c.id == cid), None)
        if ch and ch is not self.current:
            self._ch_var.set(ch.display_name)
            self._src_var.set(ch.source_name or ch.source_id)
            self.fav_star.configure(text="★" if self.favorites.is_fav(ch.id) else "☆")

    def _on_double(self, _event=None) -> None:
        sel = self.tree.selection()
        if not sel:
            return
        cid = sel[0]
        ch = next((c for c in self.visible if c.id == cid), None)
        if ch:
            self._play_channel(ch)

    def _on_context(self, event) -> None:
        row = self.tree.identify_row(event.y)
        if not row:
            return
        self.tree.selection_set(row)
        ch = next((c for c in self.visible if c.id == row), None)
        if not ch:
            return
        menu = tk.Menu(self, tearoff=0, bg=PANEL_2, fg=TEXT, activebackground=ACCENT, borderwidth=0)
        menu.add_command(label="播放", command=lambda: self._play_channel(ch))
        menu.add_command(
            label="取消收藏" if self.favorites.is_fav(ch.id) else "加入收藏",
            command=lambda: self._toggle_fav(ch),
        )
        menu.add_command(label="复制地址", command=lambda: self._copy_url(ch))
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def _copy_url(self, ch: Channel) -> None:
        self.clipboard_clear()
        self.clipboard_append(ch.url)
        self._set_status("已复制流地址")

    def _step(self, delta: int) -> None:
        if not self.visible:
            return
        if self.current:
            try:
                i = next(i for i, c in enumerate(self.visible) if c.id == self.current.id)
            except StopIteration:
                i = -1
        else:
            i = -1
        j = (i + delta) % len(self.visible)
        self._play_channel(self.visible[j])

    def _toggle_play(self) -> None:
        if not self.player:
            return
        if self.current is None:
            if self.visible:
                self._play_channel(self.visible[0])
            return
        if self.player.is_playing:
            self.player.toggle_pause()
        else:
            # 再播当前
            self.player.play(self.current.url)

    def _stop(self) -> None:
        if self.player:
            self.player.stop()
        self.live_dot.configure(text_color=MUTED)
        self.play_btn.configure(text="▶")
        self._set_status("已停止")

    def _on_volume(self, val=None) -> None:
        try:
            v = int(float(val if val is not None else self.vol_slider.get()))
        except Exception:
            v = int(self._vol_var.get())
        self._vol_var.set(v)
        self.config_obj.settings["volume"] = v
        if self.player:
            self.player.set_volume(v)
            if v > 0 and self._mute_var.get():
                self._mute_var.set(False)
                self.config_obj.settings["mute"] = False
                if self.player:
                    self.player.set_mute(False)
                self.mute_btn.configure(text="🔊")
        # 防抖保存
        if hasattr(self, "_vol_save_after"):
            try:
                self.after_cancel(self._vol_save_after)
            except Exception:
                pass
        self._vol_save_after = self.after(800, self.config_obj.save)

    def _toggle_mute(self) -> None:
        mute = not self._mute_var.get()
        self._mute_var.set(mute)
        self.config_obj.settings["mute"] = mute
        self.config_obj.save()
        if self.player:
            self.player.set_mute(mute)
        self.mute_btn.configure(text="🔇" if mute else "🔊")

    def _toggle_fav_current(self) -> None:
        if not self.current:
            return
        self._toggle_fav(self.current)

    def _toggle_fav(self, ch: Channel) -> None:
        now = self.favorites.toggle(
            ch.id, name=ch.name, url=ch.url, group=ch.short_group
        )
        self._set_status("已收藏" if now else "已取消收藏")
        if self.current and self.current.id == ch.id:
            self.fav_star.configure(text="★" if now else "☆")
        # 刷新列表星标
        self._apply_filter()

    _fullscreen = False

    def _toggle_fullscreen(self) -> None:
        if not self._fullscreen:
            self.attributes("-fullscreen", True)
            self._fullscreen = True
            self.fs_btn.configure(text="退出全屏")
        else:
            self._exit_fullscreen_if_needed()

    def _exit_fullscreen_if_needed(self) -> None:
        if self._fullscreen:
            self.attributes("-fullscreen", False)
            self._fullscreen = False
            self.fs_btn.configure(text="全屏")

    # ---------- sources dialog ----------
    def _open_sources_dialog(self) -> None:
        dlg = ctk.CTkToplevel(self)
        dlg.title("订阅设置")
        dlg.geometry("640x520")
        dlg.configure(fg_color=BG)
        dlg.grab_set()
        dlg.transient(self)

        ctk.CTkLabel(
            dlg,
            text="管理直播订阅源",
            text_color=TEXT,
            font=ctk.CTkFont(size=16, weight="bold"),
        ).pack(anchor="w", padx=16, pady=(16, 4))
        ctk.CTkLabel(
            dlg,
            text="启用的源会在启动/刷新时合并；本地文件优先使用 assets/ 下缓存。",
            text_color=MUTED,
            font=ctk.CTkFont(size=11),
        ).pack(anchor="w", padx=16, pady=(0, 8))

        frame = ctk.CTkScrollableFrame(dlg, fg_color=PANEL, corner_radius=10)
        frame.pack(fill="both", expand=True, padx=16, pady=8)

        rows: list[tuple[SubscriptionSource, ctk.CTkSwitch]] = []
        for src in self.config_obj.sources:
            row = ctk.CTkFrame(frame, fg_color=PANEL_2, corner_radius=8, height=64)
            row.pack(fill="x", pady=4, padx=4)
            row.pack_propagate(False)

            info = ctk.CTkFrame(row, fg_color="transparent")
            info.pack(side="left", fill="both", expand=True, padx=10, pady=6)
            ctk.CTkLabel(
                info,
                text=src.name,
                text_color=TEXT,
                font=ctk.CTkFont(size=13, weight="bold"),
                anchor="w",
            ).pack(fill="x")
            meta = f"[{'远程' if src.kind=='remote' else '本地'}] {src.note or src.location}"
            if len(meta) > 90:
                meta = meta[:90] + "…"
            ctk.CTkLabel(
                info,
                text=meta,
                text_color=MUTED,
                font=ctk.CTkFont(size=10),
                anchor="w",
            ).pack(fill="x")

            sw = ctk.CTkSwitch(
                row,
                text="启用",
                onvalue=True,
                offvalue=False,
                progress_color=ACCENT,
                button_color=MUTED,
                button_hover_color=TEXT,
                text_color=TEXT,
                command=lambda s=src: None,
            )
            sw.set(src.enabled)
            sw.pack(side="right", padx=12)
            rows.append((src, sw))

        # 添加远程源
        add_frame = ctk.CTkFrame(dlg, fg_color="transparent")
        add_frame.pack(fill="x", padx=16, pady=(4, 8))
        url_entry = ctk.CTkEntry(
            add_frame,
            placeholder_text="粘贴 m3u 订阅 URL…",
            height=36,
            fg_color=PANEL_2,
            border_color=BORDER,
            text_color=TEXT,
            placeholder_text_color=MUTED,
        )
        url_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))

        def add_remote():
            url = url_entry.get().strip()
            if not url.startswith(("http://", "https://")):
                messagebox.showwarning(__app_name__, "请输入有效的 http(s) 地址", parent=dlg)
                return
            sid = f"custom_{abs(hash(url)) % 10**8}"
            if any(s.id == sid for s in self.config_obj.sources):
                messagebox.showinfo(__app_name__, "该源已存在", parent=dlg)
                return
            name = url.rstrip("/").split("/")[-1][:32] or "自定义源"
            self.config_obj.sources.append(
                SubscriptionSource(id=sid, name=name, kind="remote", location=url, note="自定义")
            )
            self.config_obj.save()
            dlg.destroy()
            self._open_sources_dialog()
            self._refresh_async()

        ctk.CTkButton(
            add_frame,
            text="添加",
            width=72,
            height=36,
            fg_color=ACCENT,
            hover_color=ACCENT_HOVER,
            command=add_remote,
        ).pack(side="right")

        def save_close():
            for src, sw in rows:
                src.enabled = bool(sw.get())
            self.config_obj.save()
            dlg.destroy()
            self._load_async(only_ids=[s.id for s in self.config_obj.enabled_sources()])

        btns = ctk.CTkFrame(dlg, fg_color="transparent")
        btns.pack(fill="x", padx=16, pady=(4, 16))
        ctk.CTkButton(
            btns,
            text="保存并刷新",
            fg_color=ACCENT,
            hover_color=ACCENT_HOVER,
            command=save_close,
        ).pack(side="right", padx=4)
        ctk.CTkButton(
            btns,
            text="关闭",
            fg_color=PANEL_2,
            hover_color=BORDER,
            text_color=TEXT,
            command=dlg.destroy,
        ).pack(side="right", padx=4)

    # ---------- misc ----------
    def _set_status(self, text: str) -> None:
        self._status_var.set(text)
        log.info(text)

    def _on_close(self) -> None:
        try:
            geo = {
                "w": self.winfo_width(),
                "h": self.winfo_height(),
                "x": self.winfo_x(),
                "y": self.winfo_y(),
            }
            self.config_obj.settings["window"] = geo
            self.config_obj.settings["volume"] = int(self._vol_var.get())
            self.config_obj.settings["mute"] = bool(self._mute_var.get())
            self.config_obj.settings["favorite_only"] = bool(self._fav_only.get())
            self.config_obj.save()
        except Exception:
            pass
        if self.player:
            try:
                self.player.release()
            except Exception:
                pass
        self.destroy()


def run() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    app = App()
    app.mainloop()
