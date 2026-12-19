# Codex 启动动画

[![Release](https://img.shields.io/github/v/release/origin101-chen/codex-boot-animation)](https://github.com/origin101-chen/codex-boot-animation/releases)
![Platform](https://img.shields.io/badge/platform-Windows%2010%20%2F%2011-0078D4)
![.NET](https://img.shields.io/badge/.NET%20Framework-4.x-512BD4)
![License](https://img.shields.io/badge/license-MIT-green)

![预览](docs/preview.gif)

一个给 **ChatGPT 桌面版 / Codex** 用的开机片头 + 主题：启动应用时先播 7.6 秒无声动画，播完淡出；进入主界面后叠上一套全景背景与圆形头像，并自动避开界面上的输入框、按钮和媒体卡片。

- 1080p / 60fps / 7.6 秒（456 帧）/ 无声，成片约 23 Mbps
- 片头结束后显示主题层：全景背景图（缓慢漂移）+ 左上角圆形头像
- 通过 UI Automation 读取界面布局，自动为侧栏、输入框、菜单、视频卡片等让位
- 主题窗口跟随 ChatGPT 窗口移动 / 缩放 / 最小化；应用全屏、失焦或最小化时自动隐藏
- 片头按 `Esc` 或单击鼠标随时跳过
- 不修改 ChatGPT 的安装、不写注册表、不加开机自启

![主题背景](docs/panorama.png)

## 下载

**[⬇ 下载 codex-boot-animation-windows-x64.zip](https://github.com/origin101-chen/codex-boot-animation/releases/latest)**（Release 页面，约 25 MB）

解压后即可使用。

## 使用方法（Windows）

1. 解压整个压缩包（不要只把 exe 拖出来，动画和主题素材要和它放在同一层目录）。
2. 电脑上需已安装 Microsoft Store 版 ChatGPT 桌面应用。
3. 双击 `CodexTheme.exe`：它附着到 ChatGPT 窗口，首次进入主界面时播放片头，播完淡出并显示主题。
4. 想一步到位「拉起应用 + 播片头」：双击包内的 `启动 Codex.cmd`，或运行 `CodexTheme.exe --launch`。

可选参数：

| 参数 | 作用 |
| --- | --- |
| `--launch` | 先拉起 ChatGPT 桌面版，再附着播放片头 |
| `--attach` | 静默附着：不主动播片头，只显示主题 |
| `--stop` | 关闭正在运行的主题实例 |

只想看视频的话，直接打开包内的 `Codex.mp4`。

## 从源码构建

程序是纯 .NET Framework 4.x 的 WPF 应用，不依赖第三方库。

```powershell
# 在仓库根目录执行
.\build.ps1
```

脚本调用系统自带的 `csc.exe`，把 `src\CodexTheme.cs` 编译成 `CodexTheme.exe`。产物需要和 `Codex.mp4`、`poster.jpg`、`tail.jpg`、`panorama.png`、`avatar.jpg` 放在同一目录才能运行。

手工编译等价命令：

```powershell
$csc = "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
$as  = "$env:WINDIR\Microsoft.NET\assembly"
& $csc /target:winexe /optimize+ /out:CodexTheme.exe /win32manifest:src\theme.manifest `
  /r:"$as\GAC_32\PresentationCore\v4.0_4.0.0.0__31bf3856ad364e35\PresentationCore.dll" `
  /r:"$as\GAC_MSIL\PresentationFramework\v4.0_4.0.0.0__31bf3856ad364e35\PresentationFramework.dll" `
  /r:"$as\GAC_MSIL\WindowsBase\v4.0_4.0.0.0__31bf3856ad364e35\WindowsBase.dll" `
  /r:"$as\GAC_MSIL\System.Xaml\v4.0_4.0.0.0__b77a5c561934e089\System.Xaml.dll" `
  /r:"$as\GAC_MSIL\UIAutomationClient\v4.0_4.0.0.0__31bf3856ad364e35\UIAutomationClient.dll" `
  /r:"$as\GAC_MSIL\UIAutomationTypes\v4.0_4.0.0.0__31bf3856ad364e35\UIAutomationTypes.dll" `
  src\CodexTheme.cs
```

> 源码文件使用 UTF-8 with BOM 保存。用无 BOM 的 UTF-8 交给 `csc` 编译时，中文界面文字会变成乱码。

## 目录结构

```
.
├─ src/
│  ├─ CodexTheme.cs    主题与片头主程序（窗口跟随、布局避让、片头播放）
│  └─ theme.manifest   DPI 感知清单（PerMonitorV2）
├─ tools/
│  ├─ build_film.py          初版成片脚本（三张原画 → 1080p60）
│  └─ build_film_master.py   4K 母版精修脚本（按骨架重绘，需自备母版）
├─ docs/
│  ├─ poster.jpg       封面图
│  ├─ preview.gif      README 动图预览
│  ├─ panorama.png     主题全景背景
│  └─ avatar.jpg       圆形头像素材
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

## 主题是怎么做的

1. 用 `shell:AppsFolder\OpenAI.Codex_2p2nqsd0c76g0!App` 拉起应用（`--launch`），并每 250ms 轮询 `ChatGPT` 进程主窗口，确认它属于 `\WindowsApps\OpenAI.Codex_`。
2. 片头阶段：叠一个无边框 WPF 覆盖层播放 `Codex.mp4`（`poster.jpg` 占位，`tail.jpg` 淡出），播完或跳过即关闭。
3. 主题阶段：通过 UI Automation 读取界面控件树，拿到窗口客户区并扣除侧栏、输入框、卡片、菜单等需要完整露出的区域，得到主题层的可见遮罩。
4. 主题层是挂在 ChatGPT 窗口 owner 链上的无边框 WPF 窗口：`panorama.png` 以 28% 不透明度铺底并做 16 秒周期慢漂移，`avatar.jpg` 裁成圆形显示在左上角。
5. 应用失焦、最小化、全屏，或布局读取失败时自动隐藏/复位，避免挡在原生界面上。

## 说明

这是个人制作的主题与启动动画，与 OpenAI 无关。程序只负责播放视频、叠加透明主题层和读取界面布局，不注入进程、不挂钩、不修改应用数据，以 `asInvoker` 权限运行。
