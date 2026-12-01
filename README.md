# MiMo 网络电视（桌面版 · 可安装）

不依赖浏览器的桌面网络电视：加载订阅 m3u → 分组/搜索/收藏 → 内嵌 VLC 直接播放。

## 安装（推荐）

1. 确认已安装 **VLC 3.x**（默认路径 `C:\Program Files\VideoLAN\VLC`）
2. 双击 **`MiMoIPTV-Setup.exe`**
3. 按向导完成安装（默认装到 `%LOCALAPPDATA%\Programs\MiMoIPTV`，无需管理员）
4. 从桌面或开始菜单启动 **MiMo 网络电视**

卸载：控制面板 / 设置 → 应用 → MiMo 网络电视，或开始菜单中的「卸载」。

## 功能

- **订阅源管理**：内置附件公开源（Guovin / bestK / iptv-org），可开关、可粘贴自定义 m3u URL
- **刷新源**：重新拉取全部已启用订阅，并强制重测连通性
- **检测可用 / 隐藏死链**：并发探测流地址；未连通频道不进选择页（可开关）
- **频道浏览**：左侧分组、顶部搜索、右侧列表；同名多线路自动切换
- **收藏夹**：星标收藏，可「仅看收藏」
- **内嵌播放**：python-vlc + 本机 VLC，画面在应用窗口内，不跳转浏览器
- **播放控制**：播放/暂停、上一个/下一个、音量、静音、全屏
- **快捷键**：`空格` 播放暂停 · `←/→` 换台 · `F` 全屏 · `M` 静音 · `Esc` 退出全屏

### 连通性检测说明

- 检测结果缓存在 `%LOCALAPPDATA%\MiMoIPTV\probe_cache.json`（默认 TTL 45 分钟）
- 播放失败会自动标记死链、从列表移除，并尝试同名下一条线路
- 左侧「隐藏死链」默认开启；关闭后可显示全部（含未检测频道）

## 从源码运行（开发者）

```bash
pip install -r requirements.txt
python main.py
```

或双击 `启动电视.bat`（需先安装依赖；若用 setup 安装则不必）。

## 目录说明

```
iptv/
  main.py / build_entry.py   # 源码入口 / 打包入口
  MiMoIPTV.spec              # PyInstaller 配置
  installer.nsi              # NSIS 安装脚本
  MiMoIPTV-Setup.exe         # 可安装包（交付物）
  mimo_iptv/                 # 应用包
  assets/                    # 本地 m3u 缓存（随安装包分发）
  dist/MiMoIPTV/             # PyInstaller 构建输出
  requirements.txt
```

安装后用户数据在：`%LOCALAPPDATA%\MiMoIPTV\`（设置、收藏、远程源缓存）。

## 重新打包

```bash
# 1) 构建应用
python -m PyInstaller --noconfirm --clean MiMoIPTV.spec

# 2) 生成安装包（需 NSIS makensis）
makensis installer.nsi
# 输出：MiMoIPTV-Setup.exe
```

## 附件订阅链接（已写入默认源）

| 名称 | 地址 | 说明 |
|------|------|------|
| Guovin 默认总表 | `https://raw.githubusercontent.com/Guovin/iptv-api/gd/output/result.m3u` | IPv4/IPv6 混合 |
| Guovin 仅 IPv4 | `.../ipv4/result.m3u` | 无 IPv6 用这份 |
| Guovin CDN 备用 | `https://cdn.jsdelivr.net/gh/Guovin/iptv-api@gd/output/result.m3u` | raw 打不开时换这个 |
| iptv-org 中国 | `https://iptv-org.github.io/iptv/countries/cn.m3u` | 央视/卫视/地方台 |
| iptv-org 全球 | `https://iptv-org.github.io/iptv/index.m3u` | 量大，默认关闭 |
| bestK 国内 | `https://raw.githubusercontent.com/bestK/iptv/main/iptv.m3u` | 央视/卫视分组 |

本地 `assets/` 已缓存：`guovin.m3u`、`guovin_ipv4.m3u`、`bestk.m3u`、`cn.m3u`。

## 使用建议

1. **默认门槛**：家庭宽带 720p / 0.5 MiB/s 通常够用；4K 可上调分辨率与速率门槛（若自建 Guovin 筛选）。
2. **装好不等于有台**：工具不内置稳定数据源，直播源易失效，依赖定期重测与自动剔除死链。
3. **版权合规**：只用自己有权观看的源；不要公开转发、转卖筛出的列表。推流仅限自有/已授权内容。
4. **日常维护**：偶尔补充仍有源的订阅，重测与过滤交给定时任务（若使用 Guovin 等筛选项目）。

## 同类项目

- **Guovin/iptv-api**：聚合 + 测速筛选 + 订阅输出
- **bjzhou/iptv-collector**：关键词白名单 + FFmpeg 质检
- **new2025lu/iptv-hub**：FastAPI + Web 控制台 + Docker
- **iptv-org/iptv**：最大公开频道合集，不做本地测速筛选

## 免责声明

本程序仅为个人播放工具与框架，不包含、不提供、不托管任何直播源或受版权保护的节目。使用者对获取、分发、播放的内容独立负责。
