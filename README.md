# Codex 启动动画

[![Release](https://img.shields.io/github/v/release/origin101-chen/codex-boot-animation)](https://github.com/origin101-chen/codex-boot-animation/releases)
![Platform](https://img.shields.io/badge/platform-Windows%2010%20%2F%2011-0078D4)
![.NET](https://img.shields.io/badge/.NET%20Framework-4.x-512BD4)
![License](https://img.shields.io/badge/license-MIT-green)

![预览](docs/preview.gif)

一个给 **ChatGPT 桌面版 / Codex** 用的开机片头动画：启动应用时先播 7.6 秒无声动画，播放完淡出，进入正常的 Codex 界面。

- 1080p / 60fps / 7.6 秒（456 帧）/ 无声，成片约 23 Mbps
- 覆盖在应用窗口上播放，播完自动淡出并退出
- 按 `Esc` 或单击鼠标可以随时跳过
- 不修改 ChatGPT 的安装、不写注册表、不加开机自启

## 下载

**[⬇ 下载 codex-boot-animation-windows-x64.zip](https://github.com/origin101-chen/codex-boot-animation/releases/latest)**（Release 页面，约 23 MB）

解压后即可使用。

## 使用方法（Windows）

1. 解压整个压缩包（不要只把 exe 拖出来，动画文件要和它放在同一层目录）。
2. 电脑上需已安装 Microsoft Store 版 ChatGPT 桌面应用。
3. 双击 `Start-Codex.exe`：它会拉起 ChatGPT，等窗口出现后播放片头。
4. 想看片头时就从启动器进入；正常双击 ChatGPT 图标则没有动画。

只想看视频的话，直接打开包内的 `Codex.mp4`。

## 从源码构建

启动器是纯 .NET Framework 4.x 的 WPF 程序，不依赖第三方库。

```powershell
# 在仓库根目录执行
.\build.ps1
```

脚本会调用系统自带的 `csc.exe`，把 `src\Launcher.cs`、`src\Playback.cs` 和 `theme.manifest` 编译成 `Start-Codex.exe`。产物需要和 `Codex.mp4`、`poster.jpg`、`tail.jpg` 放在同一目录才能运行。

手工编译等价命令：

```powershell
$csc = "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
$as  = "$env:WINDIR\Microsoft.NET\assembly"
& $csc /target:winexe /optimize+ /out:Start-Codex.exe /win32manifest:src\theme.manifest `
  /r:"$as\GAC_32\PresentationCore\v4.0_4.0.0.0__31bf3856ad364e35\PresentationCore.dll" `
  /r:"$as\GAC_MSIL\PresentationFramework\v4.0_4.0.0.0__31bf3856ad364e35\PresentationFramework.dll" `
  /r:"$as\GAC_MSIL\WindowsBase\v4.0_4.0.0.0__31bf3856ad364e35\WindowsBase.dll" `
  /r:"$as\GAC_MSIL\System.Xaml\v4.0_4.0.0.0__b77a5c561934e089\System.Xaml.dll" `
  src\Launcher.cs src\Playback.cs
```

> 源码文件使用 UTF-8 with BOM 保存。用无 BOM 的 UTF-8 交给 `csc` 编译时，中文提示框会变成乱码。

## 目录结构

```
.
├─ src/
│  ├─ Launcher.cs      启动 Codex、等待窗口、计算窗口区域
│  ├─ Playback.cs      无边框全屏覆盖层，播放 mp4 并淡出
│  └─ theme.manifest   DPI 感知清单（PerMonitorV2）
├─ tools/
│  ├─ build_film.py          初版成片脚本（三张原画 → 1080p60）
│  └─ build_film_master.py   4K 母版精修脚本（按骨架重绘，需自备母版）
├─ docs/
│  ├─ poster.jpg       封面图
│  └─ preview.gif      README 动图预览
├─ build.ps1           一键编译脚本
└─ README.md
```

## 动画是怎么做的

画面由三张关键帧原画（预备 / 睁眼 / 收势）构建。初版用 `tools/build_film.py` 做镜头缓动、光斑与粒子合成。

当前成片走的是 4K 母版精修流程：先把三张原画重绘放大到 3840×2160 以上，再由 `tools/build_film_master.py` 按 `1672×941` 的动画骨架做眼部开合、嘴型、布料与翅膀的逐帧形变和重采样，最后编码成 1920×1080 / 60fps / 456 帧、约 23 Mbps 的无声 mp4。母版图体积大，不随仓库分发。

```powershell
pip install opencv-python numpy pillow scipy

# 初版：三张 cel → 成片
python tools\build_film.py

# 精修：4K 母版 → 成片（masters 目录需含 shut / awake / base 三张 ≥3840×2160 的对齐图）
python tools\build_film_master.py <art> <masters> <out>
```

两套脚本都要求本机可用的中文字体；精修脚本默认使用 `C:\Windows\Fonts\BASKVILL.TTF` 渲染标题，可用 `--font` 指定。

## 工作原理

1. 用 `shell:AppsFolder\OpenAI.Codex_2p2nqsd0c76g0!App` 拉起应用。
2. 每 180ms 轮询一次 `ChatGPT` 进程的主窗口，确认它在前台且未最小化。
3. 拿到窗口客户区矩形后，叠一个无边框 WPF 窗口播放 `Codex.mp4`，播完淡出关闭。

如果 25 秒内没等到窗口，启动器直接退出，不阻塞正常使用。

## 说明

这是个人制作的启动动画，与 OpenAI 无关。启动器只负责播放视频和唤起应用，不注入、不挂钩、不读取应用数据。
