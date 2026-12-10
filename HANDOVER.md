# MusicSplit 项目交接与记忆文档

> 最后更新：2026-12-10
> 状态：**三端功能完整；服务端/网关加固、Android 体验、WPF 收尾与自动化门禁已落地；pytest 14 项 + verify.bat + 五项端到端全部通过**

---

## 一、项目目标

一套完整的「人声 / 伴奏分离」多端方案：

| 端 | 技术栈 | 状态 |
| --- | --- | --- |
| 分离引擎（PC GPU） | Python 3.10 + FastAPI + Demucs 4.1 + PyTorch 2.14 CUDA | ✅ 已跑通 |
| 网关 + Web 控制台 | Node.js 25 + 原生 HTTP + 零构建前端 | ✅ 已跑通 |
| WPF 桌面端 | .NET 8 + WPF（无第三方依赖） | ✅ 已跑通 |
| Android 应用 | Kotlin + Compose + OkHttp | ✅ 已跑通（含任务恢复、通知、保存音乐库） |

所有端共用同一套 REST 接口。WPF 和安卓既可连网关（8711），也可直连引擎（8710）。

**用户明确的需求演进：**
1. 最初要 WPF + Android 双端分离
2. 选择「PC GPU 服务 + 双端客户端」架构，2 轨（人声/伴奏）
3. 要求自动安装安卓构建环境并出 APK
4. **中途追加：增加一个本地可启动的 NodeJS 界面，WPF 和 Android 均能连接使用**（已实现为网关 + Web 控制台）

---

## 二、目录结构

```
E:\ToolDevelop\MusicVoiceSplit\
├─ server/                      Python 分离引擎
│  ├─ musicsplit_server/
│  │  ├─ config.py              配置（环境变量覆盖）
│  │  ├─ jobs.py                任务模型 + JSON 持久化 + 自动清理
│  │  ├─ media.py               ffmpeg 探测/解码/编码
│  │  ├─ worker.py              常驻分离子进程（JSON 行协议，支持取消）
│  │  ├─ worker_manager.py      子进程生命周期 + 串行调度
│  │  ├─ app.py                 FastAPI 路由 + UDP 局域网发现
│  │  └─ __main__.py            启动入口
│  ├─ scripts/
│  │  ├─ smoke_test.py          端到端冒烟（可测网关或引擎）
│  │  └─ cancel_test.py         取消功能验证
│  ├─ tests/                    pytest 单元/接口测试（14 项）
│  └─ requirements.txt
├─ nodejs/                      网关 + Web 控制台
│  ├─ server/
│  │  ├─ index.mjs              HTTP 服务、/api 流式代理、UDP 广播、静态服务
│  │  ├─ config.mjs             配置读写（data/config.json）
│  │  └─ engine-manager.mjs     引擎进程托管（自动拉起/停止/重启）
│  ├─ public/                   单页控制台（index.html / styles.css / app.js）
│  ├─ scripts/
│  │  ├─ ui_test.py             Playwright 端到端 UI 测试
│  │  └─ proxy_test.py          网关代理完整性测试
│  └─ package.json
├─ wpf/MusicSplit.Desktop/      WPF 桌面端
│  ├─ Themes/Dark.xaml          完整深色主题（与 Web 视觉一致）
│  ├─ Models/Dtos.cs            API 数据契约
│  ├─ Services/
│  │  ├─ SplitApiClient.cs      HttpClient 封装（上传进度/下载/错误解析）
│  │  ├─ SettingsStore.cs       设置持久化（%AppData%\MusicSplit）
│  │  └─ AudioPlayer.cs         MediaPlayer 试听 + 缓存
│  ├─ ViewModels/               MainViewModel / StemItemViewModel / 命令
│  ├─ Converters/               值转换器
│  ├─ MainWindow.xaml(.cs)
│  ├─ App.xaml(.cs)             全局异常 + --capture / --selftest（需 MUSICSPLIT_DEV_TOOLS=1）
│  └─ scripts/                  截图/抓窗口 PowerShell 脚本
├─ wpf/StyleProbe/              资源键校验工具（CI 用，非产品代码）
├─ android/                     Android 工程
│  ├─ app/src/main/java/com/vectortide/musicsplit/
│  │  ├─ MainActivity.kt        Compose 入口 + 分享 Intent 接收
│  │  ├─ data/
│  │  │  ├─ Models.kt           数据模型
│  │  │  ├─ SplitApiClient.kt   OkHttp 客户端（上传进度/下载/流式保存）
│  │  │  ├─ DiscoveryService.kt 三重发现（网关/网段扫描/UDP 广播）
│  │  │  ├─ MusicLibrarySaver.kt 写入 Music/MusicSplit（MediaStore）
│  │  │  └─ SettingsStore.kt    DataStore 偏好（含上次任务 ID）
│  │  └─ ui/
│  │     ├─ MainViewModel.kt    状态机 + 轮询 + 播放 + 任务恢复 + 保存
│  │     ├─ MainScreen.kt       Compose 界面
│  │     ├─ Components.kt       复用组件
│  │     ├─ Notifications.kt    完成/失败通知（后台才发）
│  │     └─ theme/              配色 + 字体（与桌面端一致）
│  ├─ scripts/
│  │  ├─ e2e_test.py            安装+启动+分享 Intent+崩溃检查
│  │  ├─ full_flow_test.py      全链路（识别→设置→分离→播放）
│  │  └─ ui_flow_test.py        纯 UI 点击流程（较脆弱，备用）
│  └─ build.gradle.kts 等
├─ start-all.bat                一键启动引擎+网关+打开浏览器
├─ start-engine.bat / start-gateway.bat
├─ build-wpf.bat / build-android.bat
├─ verify.bat                   质量门禁（打包/上传前必跑，--fast 跳过 Android）
├─ README.md                    完整使用文档
└─ .gitignore
```

---

## 三、环境（本机已装好，勿重复安装）

| 组件 | 版本 | 路径 |
| --- | --- | --- |
| .NET SDK | 10.0.102（含 8.0 运行时） | `C:\Program Files\dotnet` |
| Python | 3.10.6 | PATH |
| torch | 2.14.0+cu130（CUDA 可用） | 用户 site-packages |
| demucs | 4.1.0 | 同上 |
| ffmpeg | N-78758 | PATH |
| Node.js / npm | 25.8.2 / 11.11.1 | PATH |
| JDK 17 | Temurin 17.0.21.1 | **`D:\AndroidTools\jdk\jdk-17.0.21.1+2`** |
| Android SDK | platform 34/35, build-tools 34/35, platform-tools | **`D:\AndroidTools\sdk`** |
| Gradle | 8.13 | **`D:\AndroidTools\gradle\gradle-8.13`** |
| GPU | RTX 4060 Laptop 8GB | — |

> ⚠️ **重要**：Android 工具链必须放在 **纯英文路径**（D:\AndroidTools），
> 放在 `C:\Users\徐鹏\...` 这类中文路径下，.bat 包装器会解析失败。
> 原始的 `C:\Users\徐鹏\AndroidTools` 是失败的尝试，可删除。

**模拟器**：已创建 AVD `musicsplit_test`（android-34 google_apis x86_64），
**当前已关闭**（需要时按下方命令启动，`emulator-5554`）。

---

## 四、启动与构建命令（明天直接用）

### 启动整套服务

```bat
cd /d E:\ToolDevelop\MusicVoiceSplit
start-all.bat
```

网关会打印局域网地址，例如 `http://192.168.31.34:8711/`。

### 只启动引擎（WPF/安卓直连 8710）

```bat
start-engine.bat
```

### 构建 WPF

```bat
build-wpf.bat
```
或：
```powershell
dotnet build "wpf\MusicSplit.Desktop\MusicSplit.Desktop.csproj"
```

### 构建 Android（必须设置环境变量）

```powershell
$root = "D:\AndroidTools"
$env:JAVA_HOME = "$root\jdk\jdk-17.0.21.1+2"
$env:ANDROID_HOME = "$root\sdk"
$env:Path = "$env:JAVA_HOME\bin;$env:Path"
& "$root\gradle\gradle-8.13\bin\gradle.bat" :app:assembleDebug --no-daemon --console=plain
```
产物：`android\app\build\outputs\apk\debug\app-debug.apk`（约 16.8 MB）

### 质量门禁（生成部署包 / 上传前必跑）

```bat
verify.bat          REM 全量：compileall + pytest + node --check + WPF Release + Android
verify.bat --fast   REM 跳过 Android，其余全跑
```

任何一步失败都会以非 0 退出并提示 `VERIFY FAILED`，此时**禁止打包与上传**。
Android 步骤需要 `JAVA_HOME` / `ANDROID_HOME` / `GRADLE_BIN`（缺省回退 PATH 中的 gradle）。

### 启动模拟器

```powershell
$root = "D:\AndroidTools"
$env:Path = "$root\sdk\platform-tools;$root\sdk\emulator;$env:Path"
& "$root\sdk\emulator\emulator.exe" -avd musicsplit_test -no-snapshot-load -no-boot-anim -gpu swiftshader_indirect -no-audio
```
模拟器启动到可用约需 **3 分钟**，可用 `adb wait-for-device` + `getprop sys.boot_completed` 判断。

模拟器访问宿主机用 **`10.0.2.2`**（不是 127.0.0.1）。

---

## 五、已验证通过的功能

### 分离引擎 ✅
- 8 秒音频：**1.8 秒**（模型已常驻）
- 冷启动首次：**8 秒**（已优化：本地缓存优先，避免 HuggingFace 超时重试 90 秒）
- 4 分钟音频：可正常处理
- 取消任务：**< 1 秒**生效（Demucs callback 抛 KeyboardInterrupt）
- 2 轨 / 4 轨 / WAV / FLAC / MP3 全部正常
- 中文文件名下载头正确（`filename*=UTF-8''...`）
- Range 请求返回 206（支持拖动播放）

关键优化 `_load_model()`：先查本地 `.th` 权重，有则设 `HF_HUB_OFFLINE=1` 直接加载。
**这是本项目最重要的性能修复，从 96s → 8s。**

### 网关 ✅
- `/api/*` 流式代理（含 multipart 上传、SSE、Range）
- 自动拉起引擎（实测从零启动到就绪约 35 秒）
- 目录穿越已拦截（返回 404，不泄露文件）
- 畸形 URL 编码返回 400（不再抛未捕获异常）
- 缺失静态资源返回 404（不再错误回退到 index.html）
- `/gw/info`、`/gw/config`、`/gw/engine/{start,stop,restart}` 全部正常
- 所有 `POST /gw/*` 校验 `Content-Type: application/json` + Host/Origin 白名单
- `enginePython` 自定义路径仅允许仓库内解释器、名为 python 的解释器或 `MUSICSPLIT_PYTHON`
- SIGINT/SIGTERM 优雅关闭：先等引擎 8s，再 15s 强制退出，防重入
- UDP 广播 + 局域网地址列出

`proxy_test.py` 全部 14 项 PASS。

### Web 控制台 ✅
- Playwright 全流程通过：拖拽 → 上传 → 进度 → 结果 → 播放器
- 无 console error
- 音频 206 Range 正常

### WPF ✅
- `--selftest` 端到端通过：2 条音轨，0.5 秒，CUDA（需 `MUSICSPLIT_DEV_TOOLS=1`）
- `--capture` 可把界面渲染成 PNG（绕过 DWM 抓屏黑图问题，同样需开发者开关）
- 历史任务支持删除（二次确认，运行中的任务会拒绝删除）
- 界面渲染正确（已修复：`Foreground` 误用 TextBlock 的 Style 资源；TextBox 自定义模板不渲染文字）

### Android ✅
已验证（2026-12-10 全链路复测通过，含新构建 APK）：
- APK 安装启动无崩溃
- 界面渲染完全正确（深色主题、渐变、分段控件）
- **自动发现成功**：连上 `http://10.0.2.2:8710`，显示「引擎就绪 · CUDA」
- 分享 Intent 接收文件成功（文件名、大小正确显示）
- **服务端确认收到分离请求并完成**：`musicsplit-e2e.wav`，4 轨，MP3，done
- 重新连接后可恢复上次任务：运行中继续轮询，已完成直接回填结果
- 取消等待改为可提前退出的循环，不再固定空转 12 秒
- 任务在后台完成/失败时发系统通知（前台不发；API 33+ 首次启动申请权限）
- 音轨「保存到音乐库」：Android 10+ 走 MediaStore（`Music/MusicSplit`），8/9 写公共目录并扫描
  （模拟器为 API 34，走 MediaStore 分支；8/9 分支未在真机验证）

---

## 六、本轮改进（2026-12-10）

### 服务端（P0/P1）
- **S1 幽灵任务**：上传失败（413 / 空文件 / 解码失败 / 取消 / 磁盘错误）时删除任务记录与目录，`/api/jobs` 不再出现空任务（`app.py`）。
- **S2 磁盘清理**：`JobStore.prune()` 加锁、目录删除移出锁外；新增 `drop_intermediates()`，任务进入终态时删除 `source.*` / `working.wav` / `*.tmp.wav`，失败/取消同时删除半成品 outputs（`jobs.py` / `worker_manager.py`）。
- **S3 ffprobe**：`probe_audio` 优先调用与 ffmpeg 同目录的 `ffprobe`，失败自动回退原解码探测（`media.py`）。
- **S4 异常脱敏**：500 统一返回「服务器内部错误，请查看引擎日志。」，完整栈只进日志（`app.py`）。

### 网关（安全加固）
- **G1**：`POST /gw/*` 强制 `application/json`、Host 白名单、Origin 与 Host 一致；`enginePython` 自定义路径白名单。
- **G3**：优雅关闭（先停引擎 8s，超时强制退出，防重入）。
- **G4**：畸形 URL 编码返回 400，不再抛未捕获异常。

### WPF
- **W1** 历史任务删除按钮 + 二次确认（运行中的任务拒绝删除）。
- **W2** 删除未使用的 `GetGatewayInfoAsync` / `GatewayInfoResponse` / `AudioPlayer.ClearCache`。
- **W3** `--capture` / `--selftest` 需 `MUSICSPLIT_DEV_TOOLS=1`，正式版不会被参数误用或拖慢启动。

### Android
- **A1** 恢复上次任务：DataStore 记录 `lastJobId`，连接成功后运行中继续轮询、已完成回填结果。
- **A2** 取消确认循环改为可提前 `break`，不再固定空转。
- **A3** 后台完成/失败通知：`POST_NOTIFICATIONS` 运行时申请，前台不打扰。
- **A4** 保存到音乐库：MediaStore 流式写入，Android 10+ 无需存储权限。

### 测试与门禁
- **T1** `server/tests/`：14 项 pytest（prune、drop_intermediates、ffprobe 解析、JobRecord 往返、413/空文件/非法扩展名不留幽灵任务）。
- **T2** `verify.bat`：compileall + pytest + node --check + WPF Release + Android Debug；`--fast` 跳过 Android。**打包前必跑**。
- **T3** `android/scripts/full_flow_test.py` 改为轮询服务端任务状态判定完成，UI 截图仅作证据。

---

## 七、已知问题与待改进项

### 次要问题（不阻塞使用）

1. **`ui_flow_test.py` 较脆弱**
   DocumentsUI 点文件时会打开预览播放器而非选中。
   建议后续统一用 `full_flow_test.py`（走分享 Intent）作为主测试。

2. **Android release 签名**
   `build.gradle.kts` 里 release 暂时复用 debug 签名，
   正式发布前需替换为自己的 keystore。

3. **网关默认未启用 token 鉴权**
   局域网内任何设备都能调用，目前靠 Host/Origin + content-type 校验。
   若要在不可信网络使用，应加 `MUSICSPLIT_TOKEN` 并在三端注入。

4. **历史遗留中间文件**
   本次已加终态清理，但旧版本产生的 `source.*` / `working.wav` 仍在 `server/data/jobs`。
   可手动删除（保留 `job.json` 与 `outputs`）：
   ```powershell
   Get-ChildItem server\data\jobs -Recurse -File |
     Where-Object { $_.Name -match 'source\.|working\.wav|\.tmp\.wav' } |
     Remove-Item -Force
   ```

5. **`StyleProbe` 项目**
   这是 XAML 资源键校验工具，属于开发辅助，可保留也可删除。

6. **`wpf/scripts/` 下的截图脚本**
   `capture-window.ps1` 对 WPF 抓出黑图（PrintWindow 与 DirectComposition 不兼容），
   已被 `--capture` 内置参数取代（需 `MUSICSPLIT_DEV_TOOLS=1`），这些脚本可以清理。

### 性能备注

- 首次启动引擎会加载模型到显存（约 3~5 秒）
- 热态下单首 5 分钟歌曲约 10~20 秒（RTX 4060）
- CPU 模式会慢 10 倍以上

---

## 八、接口速查

### 引擎 / 网关共用

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/health` | 服务+引擎状态、能力上限 |
| POST | `/api/jobs` | 上传并创建任务（multipart: file, stem_mode, output_format） |
| GET | `/api/jobs?limit=N` | 任务列表 |
| GET | `/api/jobs/{id}` | 任务详情 |
| POST | `/api/jobs/{id}/cancel` | 取消 |
| DELETE | `/api/jobs/{id}` | 删除 |
| GET | `/api/jobs/{id}/events` | SSE 进度流 |
| GET | `/api/jobs/{id}/audio/{stem}` | 内联播放（Range） |
| GET | `/api/jobs/{id}/files/{stem}` | 下载（中文文件名） |

**响应结构**：列表 `{"jobs":[...],"count":N}`；单个 `{"job":{...}}`；
创建任务 `201 {"job":{...}}`；错误 `{"detail":"..."}`

**`stem` 取值**：`vocals` / `no_vocals` / `drums` / `bass` / `other`
**`stem_mode`**：`vocals`（2 轨）/ `four`（4 轨）
**`output_format`**：`wav` / `flac` / `mp3`

### 网关专有

| 方法 | 路径 |
| --- | --- |
| GET | `/gw/info` |
| GET/POST | `/gw/config` |
| GET | `/gw/engine` |
| POST | `/gw/engine/start` `/stop` `/restart` |

---

## 九、配置项

### 引擎（环境变量）

| 变量 | 默认 |
| --- | --- |
| `MUSICSPLIT_HOST` | `0.0.0.0` |
| `MUSICSPLIT_PORT` | `8710` |
| `MUSICSPLIT_DATA_DIR` | `server/data` |
| `MUSICSPLIT_MODEL` | `htdemucs` |
| `MUSICSPLIT_DEVICE` | `auto` |
| `MUSICSPLIT_SHIFTS` | `1` |
| `MUSICSPLIT_OVERLAP` | `0.25` |
| `MUSICSPLIT_MAX_UPLOAD_MB` | `300` |
| `MUSICSPLIT_KEEP_JOBS` | `200` |
| `MUSICSPLIT_FFMPEG` | 自动查找 |
| `MUSICSPLIT_WARM_UP` | `1`（启动即后台加载模型；设 `0` 改回首个任务时才加载） |
| `MUSICSPLIT_AUTH_FILE` | 空（鉴权文件路径；网关检测到 `nodejs/data/auth.json` 时自动设置，开启 Token 登录与按用户隔离任务） |

### 网关

配置文件 `nodejs/data/config.json`，也可用环境变量：

| 变量 | 默认 |
| --- | --- |
| `MUSICSPLIT_GATEWAY_PORT` | `8711` |
| `MUSICSPLIT_ENGINE_HOST` | `127.0.0.1` |
| `MUSICSPLIT_ENGINE_PORT` | `8710` |
| `MUSICSPLIT_PYTHON` | 自动查找 |
| `MUSICSPLIT_AUTO_START` | `true` |

---

## 十、踩过的坑（避免重复踩）

1. **Kotlin 块注释嵌套**
   `/** 与分离服务 /api/* 对应的... */` 中的 `/api/*` 会开启新注释，
   导致文件末尾注释未闭合、全文件语法错误。**注释里不要写 `/*`。**

2. **WPF `Foreground="{StaticResource MutedText}"`**
   `MutedText` 是 `Style` 不是 `Brush`，运行时报 XamlParseException。
   正确写法是 `{StaticResource MutedBrush}`。已加 StyleProbe 校验工具防回归。

3. **WPF 自定义 TextBox 模板不渲染文字**
   自定义 ControlTemplate 里只有 `PART_ContentHost` 不够，
   改用系统默认模板 + 外层 Border 画圆角即可。

4. **PowerShell 5.1 读无 BOM UTF-8 脚本会乱码**
   `.ps1` 文件里不要写中文，或保存为带 BOM 的 UTF-8。

5. **`Select-String` / `Get-Content` 管道读 UTF-8 JSON 会乱码**
   中文校验请用 Python 脚本，不要用 PowerShell 直接解析。

6. **PowerShell `-replace` 重写文件会破坏编码**
   改文件内容一律用 `edit`/`write` 工具，不要用 PowerShell 读写。

7. **`adb shell cat` 读 XML 会丢内容**
   用 `adb pull` 到本地再读。

8. **模拟器 system 进程 ANR**
   冷启动 + 软件渲染时会出现 `Process system isn't responding`，
   点 Wait 即可，与本应用无关。

9. **模拟器里访问宿主机必须用 `10.0.2.2`**

10. **HuggingFace 不可达导致 90 秒重试**
    已在 `_load_model()` 用本地缓存优先 + `HF_HUB_OFFLINE=1` 解决。

11. **中文路径下 Android SDK 的 .bat 包装器失效**
    必须放纯英文路径。

---

## 十一、当前运行状态

| 项目 | 状态 |
| --- | --- |
| 引擎 8710 | ❌ 已停止（下次用 start-all.bat 启动） |
| 网关 8711 | ❌ 已停止 |
| 模拟器 emulator-5554 | ✅ 已验证后关闭（APK 已重装） |
| APK | ✅ 16.8 MB（任务恢复/通知/保存音乐库），已安装并复测通过 |
| 质量门禁 | ✅ `verify.bat` 全量通过（pytest 14 项） |
| 端到端 | ✅ smoke_test（CUDA 12.8s）、proxy_test 14 项、网关安全项、WPF selftest、Android 全链路 |

**下次开工顺序**：
1. `verify.bat` 确认改动仍全部通过
2. `start-all.bat` 启动服务
3. 启动模拟器并 `adb install -r android\app\build\outputs\apk\debug\app-debug.apk`
4. `adb -s emulator-5554 shell pm grant com.vectortide.musicsplit android.permission.READ_MEDIA_AUDIO`
5. `python android\scripts\full_flow_test.py` 跑全链路

---

## 十二、测试脚本清单

| 脚本 | 用途 | 前置 |
| --- | --- | --- |
| `verify.bat` | **质量门禁（打包前必跑）** | Python/Node/.NET；全量还需 Android 工具链 |
| `server/tests/`（pytest） | 单元/接口回归（14 项） | 无 |
| `server/scripts/smoke_test.py` | 引擎/网关端到端分离 | 服务已启动 |
| `server/scripts/cancel_test.py` | 取消功能 | 服务已启动 |
| `nodejs/scripts/proxy_test.py` | 网关代理完整性 | 服务已启动 |
| `nodejs/scripts/ui_test.py` | Web 界面全流程（Playwright） | 服务已启动 |
| `android/scripts/full_flow_test.py` | **Android 全链路（主测试）** | 模拟器 + 服务 |
| `android/scripts/e2e_test.py` | 安装+启动+崩溃检查 | 模拟器 |
| `android/scripts/ui_flow_test.py` | 纯 UI 点击（备用，较脆弱） | 模拟器 + 服务 |
| `wpf ... --selftest <file>` | WPF 端到端（需 `MUSICSPLIT_DEV_TOOLS=1`） | 服务已启动 |
| `wpf ... --capture <png>` | WPF 界面截图（需 `MUSICSPLIT_DEV_TOOLS=1`） | — |

`smoke_test.py` 支持 `MUSICSPLIT_BASE` 环境变量切换引擎/网关。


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
