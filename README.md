# MusicSplit · 人声 / 伴奏分离

一套完整的三端方案，把音乐里的人声与伴奏分离开：

- **分离引擎**（Python + Demucs）：真正的 AI 分离算力，跑在带 GPU 的电脑上（CPU 也可用）。
- **网关 + Web 控制台**（Node.js）：一键启动、浏览器里直接分离、管理引擎、暴露局域网地址。
- **WPF 桌面端**：Windows 原生客户端，拖文件即可分离、试听、下载。
- **Android 应用**：手机端上传/分离/试听/分享，自动发现局域网服务。

三端共用同一套 REST 接口，WPF 与安卓既能连网关（8711），也能直连引擎（8710）。

---

## 1. 架构

```
                    ┌──────────────────────────────┐
                    │  浏览器 Web 控制台 (public/)  │
                    └───────────────┬──────────────┘
                                    │
  ┌────────────┐        ┌───────────▼───────────┐        ┌──────────────────┐
  │ WPF 桌面端 │───────▶│  Node 网关 :8711      │───────▶│ Python 引擎 :8710│
  └────────────┘        │  · 静态页面托管        │        │ FastAPI + Demucs │
                        │  · /api/* 流式代理     │        │ 常驻 GPU 进程     │
  ┌────────────┐        │  · /gw/* 管理接口      │        │ ffmpeg 解码/编码  │
  │ Android 端 │───────▶│  · UDP 局域网发现      │        └──────────────────┘
  └────────────┘        └───────────────────────┘                 ▲
        │                                                          │
        └────────────── 也可直连 8710 ────────────────────────────┘
```

关键设计：

| 问题 | 做法 |
| --- | --- |
| 模型加载慢 | 分离在独立子进程里常驻，模型只加载一次，常驻显存 |
| 计算阻塞 API | 子进程内用独立线程跑分离，主线程继续读取消命令 |
| 取消任务 | 通过 Demucs 的 callback 抛 `KeyboardInterrupt` 精确中止 |
| 大文件上传 | 分块落盘 + 强制大小上限，不占内存 |
| 进度实时性 | 前端轮询 / SSE 都可用，服务端按段落计算真实进度 |
| 音频拖动播放 | `FileResponse` 自带 Range 支持（实测 206） |

---

## 2. 快速开始

### 2.1 环境要求

| 组件 | 版本 | 说明 |
| --- | --- | --- |
| Python | 3.10+ | 分离引擎 |
| Node.js | 20+ | 网关与 Web 界面 |
| .NET SDK | 8.0+ | WPF（Windows） |
| JDK | 17 | 构建安卓 |
| Android SDK | platform 35 + build-tools 35 | 构建安卓 |
| ffmpeg | 任意较新版本 | 解码/编码，需在 PATH 中 |

### 2.2 安装依赖

```bash
# Python 依赖
pip install -r server/requirements.txt

# GPU 加速（推荐，按显卡选择 CUDA 版本）
pip install torch torchaudio --index-url https://download.pytorch.org/whl/cu124
```

> 首次分离会自动下载 Demucs 模型（约 80 MB），请保持网络畅通。

### 2.3 一键启动

```bat
start-all.bat
```

脚本会依次启动引擎与网关，并自动打开浏览器到 `http://127.0.0.1:8711/`。

也可以分开启动：

```bat
start-engine.bat     :: 只启动引擎 :8710
start-gateway.bat    :: 只启动网关 :8711
```

### 2.4 构建客户端

```bat
build-wpf.bat        :: WPF 桌面端
build-android.bat    :: 安卓 APK
```

---

## 3. 使用流程

1. 电脑上运行 `start-all.bat`。
2. 网关控制台窗口会打印局域网地址，例如 `http://192.168.1.10:8711/`。
3. **WPF**：启动程序 → 在顶部输入该地址 → 点「连接」→ 选择文件 → 开始分离。
4. **安卓**：与电脑连同一个 Wi-Fi → 点「自动发现」或手动输入地址 → 选文件 → 分离。
5. 分离完成后可在线试听、下载；安卓还支持分享给其它应用。

---

## 4. 目录结构

```
MusicVoiceSplit/
├─ server/                      分离引擎（Python）
│  ├─ musicsplit_server/
│  │  ├─ config.py              配置（全部可用环境变量覆盖）
│  │  ├─ jobs.py                任务模型与持久化
│  │  ├─ media.py               ffmpeg 探测/解码/编码
│  │  ├─ worker.py              常驻分离子进程（JSON 行协议）
│  │  ├─ worker_manager.py      子进程生命周期与调度
│  │  └─ app.py                 FastAPI 路由 + UDP 发现
│  ├─ scripts/smoke_test.py     端到端冒烟测试
│  └─ requirements.txt
├─ nodejs/                      网关 + Web 控制台
│  ├─ server/
│  │  ├─ index.mjs              HTTP 服务、反向代理、UDP 广播
│  │  ├─ config.mjs             配置读写（config.json）
│  │  └─ engine-manager.mjs     引擎进程托管
│  ├─ public/                   单页控制台（HTML/CSS/JS，零构建）
│  └─ scripts/ui_test.py        Playwright 端到端测试
├─ wpf/MusicSplit.Desktop/      WPF 桌面端（.NET 8）
├─ android/                     Android（Kotlin + Compose）
├─ start-all.bat / start-engine.bat / start-gateway.bat
└─ build-wpf.bat / build-android.bat
```

---

## 5. 接口说明

网关与引擎暴露同名接口，网关只是把 `/api/*` 原样代理过去。

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/health` | 服务与引擎状态、能力上限 |
| POST | `/api/jobs` | 上传文件并创建任务（multipart） |
| GET | `/api/jobs` | 最近任务列表 |
| GET | `/api/jobs/{id}` | 单个任务详情（含进度） |
| POST | `/api/jobs/{id}/cancel` | 取消任务 |
| DELETE | `/api/jobs/{id}` | 删除任务与产物 |
| GET | `/api/jobs/{id}/events` | SSE 进度流 |
| GET | `/api/jobs/{id}/audio/{stem}` | 内联播放（支持 Range） |
| GET | `/api/jobs/{id}/files/{stem}` | 下载（带中文文件名） |

网关专有：

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/gw/info` | 网关信息与局域网地址 |
| GET/POST | `/gw/config` | 读写引擎地址等配置 |
| GET | `/gw/engine` | 引擎健康 + 日志 |
| POST | `/gw/engine/start|stop|restart` | 引擎进程控制 |

`POST /api/jobs` 参数：

| 字段 | 取值 | 说明 |
| --- | --- | --- |
| `file` | 文件 | 支持 mp3/wav/flac/m4a/aac/ogg/opus/wma/aiff/mp4/mkv/mov/webm/amr |
| `stem_mode` | `vocals` / `four` | 2 轨（人声+伴奏）或 4 轨（人声/鼓/贝斯/其他） |
| `output_format` | `wav` / `flac` / `mp3` | 输出格式 |

---

## 6. 配置项

### 引擎（环境变量）

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `MUSICSPLIT_HOST` | `0.0.0.0` | 监听地址 |
| `MUSICSPLIT_PORT` | `8710` | 端口 |
| `MUSICSPLIT_DATA_DIR` | `server/data` | 任务数据目录 |
| `MUSICSPLIT_MODEL` | `htdemucs` | Demucs 模型名 |
| `MUSICSPLIT_DEVICE` | `auto` | `auto` / `cuda` / `cpu` |
| `MUSICSPLIT_SHIFTS` | `1` | 时间平移次数，越大越慢质量略升 |
| `MUSICSPLIT_OVERLAP` | `0.25` | 分段重叠比例 |
| `MUSICSPLIT_MAX_UPLOAD_MB` | `300` | 单文件上限 |
| `MUSICSPLIT_KEEP_JOBS` | `200` | 保留的已完成任务数 |
| `MUSICSPLIT_FFMPEG` | 自动 | ffmpeg 路径 |

### 网关

配置保存在 `nodejs/data/config.json`，也可用环境变量覆盖：

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `MUSICSPLIT_GATEWAY_PORT` | `8711` | 网关端口 |
| `MUSICSPLIT_ENGINE_HOST` | `127.0.0.1` | 引擎地址 |
| `MUSICSPLIT_ENGINE_PORT` | `8710` | 引擎端口 |
| `MUSICSPLIT_PYTHON` | 自动查找 | Python 解释器路径（配置里自定义 `enginePython` 仅接受该变量的路径） |
| `MUSICSPLIT_AUTO_START` | `true` | 网关启动时自动拉起引擎 |

---

## 7. 测试

**提交 / 打包前先跑质量门禁**（任何一步失败都会以非 0 退出）：

```bat
verify.bat          REM compileall + pytest + node --check + WPF Release + Android
verify.bat --fast   REM 跳过 Android
```

单独运行：

```bash
# Python 单元/接口测试（14 项，无需启动服务）
python -m pytest server/tests -q

# 引擎端到端（需要引擎已在运行）
python server/scripts/smoke_test.py D:\music\test.wav mp3 vocals

# 经由网关代理测试
set MUSICSPLIT_BASE=http://127.0.0.1:8711
python server/scripts/smoke_test.py D:\music\test.wav flac four

# Web 界面端到端（Playwright）
python nodejs/scripts/ui_test.py

# WPF 端到端自检（需开启开发参数）
set MUSICSPLIT_DEV_TOOLS=1
wpf\MusicSplit.Desktop\bin\Debug\net8.0-windows\MusicSplit.Desktop.exe --selftest D:\music\test.wav
```

WPF 还支持 `--capture <png>`，把界面渲染成图片用于视觉回归。
`--selftest` / `--capture` 默认不生效，必须先设置 `MUSICSPLIT_DEV_TOOLS=1`，避免正式版被误用。

---

## 8. 常见问题

**Q：安卓连不上电脑？**

- 确认手机与电脑在同一 Wi-Fi（不要一个连 5G 一个连 2.4G 的不同网段）。
- 电脑防火墙放行 8711 与 8710 端口（首次启动时 Windows 会弹窗，请选「允许」）。
- 检查网关打印的地址，手动输入试试。

**Q：分离很慢 / 用的是 CPU？**

打开 `http://127.0.0.1:8711/`，右上角状态应显示 `引擎就绪 · CUDA`。
若显示 `CPU`，说明 PyTorch 装的是 CPU 版，需重装 CUDA 版 torch。

**Q：首次分离卡很久？**

第一次运行需要下载模型（约 80 MB），下载完成后会常驻显存，之后每次分离只需几秒。

**Q：支持多长的音频？**

默认单文件上限 300 MB（`MUSICSPLIT_MAX_UPLOAD_MB` 可调）。一首 5 分钟的歌在 RTX 4060 上约需 10~20 秒。

---

## 9. 技术要点

- **模型常驻**：Demucs 支持模型常驻显存；如果分离直接用 PyTorch，每次都会重新加载，性能差很多。这里用子进程 + JSON 行协议把模型隔离在独立进程，既常驻又不会让主服务崩掉。
- **进度计算**：Demucs 的 callback 提供 `segment_offset`，用它除以总长度得到真实进度，而不是假进度条。
- **精确取消**：在 callback 里抛 `KeyboardInterrupt`，Demucs 会在下一个分段边界停下，不会把 CPU/GPU 白算完。
- **伴奏合成**：2 轨模式下，伴奏 = 所有非人声轨道之和，能避免 `other` 轨残留人声。
- **中文文件名**：下载接口用 `filename*=UTF-8''` 编码，避免中文乱码。
- **局域网发现**：UDP 广播 + 网关优先 + /24 网段并发探测，三重保险。

---

## 10. 许可与合规

- 分离算法使用 [Demucs](https://github.com/facebookresearch/demucs)（MIT）。
- 请仅对你有权处理的音频使用本工具，遵守当地版权法规。


### Token 鉴权与任务隔离（商业部署）

设置鉴权文件后（网关启动时自动检测 `nodejs/data/auth.json`），所有 `/api/*`
接口要求 `Authorization: Bearer <token>`，任务按用户隔离：

```bash
# 在 nodejs/ 目录下管理用户（auth.json 存在即启用鉴权；删除文件即关闭）
node scripts/auth-user.mjs add <用户名>     # 创建用户，打印一次性 token（msk_ 前缀）
node scripts/auth-user.mjs remove <用户名>  # 删除用户（立即生效，引擎热加载）
node scripts/auth-user.mjs list             # 列出用户（token 打码）
```

- Web 控制台：访问时弹出登录框，粘贴 token 即可（localStorage 记住）
- WPF / Android：连接区新增「访问令牌」输入框，填写后保存
- 每个用户只能看到/操作自己提交的任务；历史匿名任务仅关闭鉴权时可见
- 公网部署：用 Nginx/Caddy 反代 HTTPS（网关只提供 HTTP），配合鉴权文件使用
- 关闭鉴权：删除 `nodejs/data/auth.json` 后重启网关
