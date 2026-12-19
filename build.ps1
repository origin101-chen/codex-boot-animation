#requires -Version 5.1
<#
  编译 Codex 主题与启动动画。
  产物：仓库根目录下的 CodexTheme.exe
  依赖：Windows 自带的 .NET Framework 4.x（csc.exe + WPF 与 UI Automation 程序集）
#>
[CmdletBinding()]
param(
    [string]$Output = "CodexTheme.exe"
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Push-Location $root
try {
    $csc = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
    if (-not (Test-Path $csc)) {
        $csc = Join-Path $env:WINDIR 'Microsoft.NET\Framework\v4.0.30319\csc.exe'
    }
    if (-not (Test-Path $csc)) { throw "找不到 csc.exe，请确认系统已安装 .NET Framework 4.x。" }

    $gac = Join-Path $env:WINDIR 'Microsoft.NET\assembly'
    $refs = @(
        (Join-Path $gac 'GAC_32\PresentationCore\v4.0_4.0.0.0__31bf3856ad364e35\PresentationCore.dll'),
        (Join-Path $gac 'GAC_MSIL\PresentationFramework\v4.0_4.0.0.0__31bf3856ad364e35\PresentationFramework.dll'),
        (Join-Path $gac 'GAC_MSIL\WindowsBase\v4.0_4.0.0.0__31bf3856ad364e35\WindowsBase.dll'),
        (Join-Path $gac 'GAC_MSIL\System.Xaml\v4.0_4.0.0.0__b77a5c561934e089\System.Xaml.dll'),
        (Join-Path $gac 'GAC_MSIL\UIAutomationClient\v4.0_4.0.0.0__31bf3856ad364e35\UIAutomationClient.dll'),
        (Join-Path $gac 'GAC_MSIL\UIAutomationTypes\v4.0_4.0.0.0__31bf3856ad364e35\UIAutomationTypes.dll')
    )
    foreach ($r in $refs) {
        if (-not (Test-Path $r)) { throw "缺少程序集：$r" }
    }

    $args = @(
        '/nologo'
        '/target:winexe'
        '/optimize+'
        "/out:$Output"
        '/win32manifest:src\theme.manifest'
    ) + ($refs | ForEach-Object { "/r:$_" }) + @('src\CodexTheme.cs')

    Write-Host "编译中：$Output"
    & $csc @args
    if ($LASTEXITCODE -ne 0) { throw "编译失败：csc 退出码 $LASTEXITCODE" }

    $exe = Get-Item (Join-Path $root $Output)
    Write-Host ("编译完成：{0}（{1:N0} 字节）" -f $exe.Name, $exe.Length)
    Write-Host "提示：把 $($exe.Name) 与 Codex.mp4、poster.jpg、tail.jpg、panorama.png、avatar.jpg 放在同一目录即可运行。" -ForegroundColor Yellow
}
finally {
    Pop-Location
}
