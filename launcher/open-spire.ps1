<#
  Watch the Spire · 静默启动器

  桌面快捷方式指向这里。要点：
    * 用 pythonw.exe 起后台进程 —— GUI 子系统，根本不分配控制台窗口，
      任务栏里不会留黑框（以前用 `cmd /c python.exe` 起，窗口会一直挂着）。
    * **不用 PATH 里的 pythonw.exe**：WindowsApps 下那个是「应用执行别名」，
      它自己会再拉起一个真实进程，结果常驻父子两个；这里先用 python.exe
      问出真实解释器路径（`sys.executable`），再从同目录取 pythonw.exe。
    * 输出全量重定向到 .sts2mon\logs\ 下的日志：pythonw 没有控制台，
      不落日志等于出错时什么都看不到。启动过程本身也写一行 trace。
    * 项目根默认自己找（脚本目录 / 上一级 / 上一级的子目录 / 再往上），
     快捷方式不用写死路径，开发版那种多套一层的结构也能认。
    * 本文件是 UTF-8 **带 BOM** 的 —— PowerShell 5.1 读无 BOM 的 UTF-8
      会按 ANSI 解析，中文变乱码。
#>
param(
    [string]$Root = '',
    [int]$Port = 8770,
    [switch]$NoOpen,
    [switch]$ShowLog
)

$ErrorActionPreference = 'Stop'

# 项目根默认自己找：从脚本所在目录往上走，直到看见 sts2mon.cmd。
# 不能简单取「上一级」——开发版的仓库是多套了一层的（launcher 在上层，
# sts2mon.cmd 在下层的项目根里），公开版是平的。往上找能同时适配两者，
# 也方便整个目录搬走、或者复制一份公开版。
if (-not $Root) {
    $start = $PSScriptRoot
    # 1) 脚本目录本身、以及它的上一级
    foreach ($cand in @($start, (Split-Path -Parent $start))) {
        if ($cand -and (Test-Path (Join-Path $cand 'sts2mon.cmd'))) { $Root = $cand; break }
    }
    # 2) 上一级的**子目录**里找（开发版就是这样：多套了一层 wts_develop-main）
    if (-not $Root) {
        $parent = Split-Path -Parent $start
        if ($parent) {
            $kids = @(Get-ChildItem -LiteralPath $parent -Directory -ErrorAction SilentlyContinue |
                      Where-Object { Test-Path (Join-Path $_.FullName 'sts2mon.cmd') })
            if ($kids.Count -eq 1) { $Root = $kids[0].FullName }
        }
    }
    # 3) 再逐级往上（把整个仓库放深一点也能用）
    if (-not $Root) {
        $probe = Split-Path -Parent $start
        while ($probe) {
            $up = Split-Path -Parent $probe
            if (-not $up -or $up -eq $probe) { break }
            $probe = $up
            if (Test-Path (Join-Path $probe 'sts2mon.cmd')) { $Root = $probe; break }
        }
    }
    if (-not $Root) { $Root = Split-Path -Parent $start }
}
if ($Root.EndsWith('\')) { $Root = $Root.TrimEnd('\') }

$logDir = Join-Path $Root '.sts2mon\logs'
$trace = Join-Path $logDir "launcher-$Port.log"
$watchLog = Join-Path $logDir "watch-$Port"

function Trace([string]$m) {
    try {
        if (-not (Test-Path $logDir)) { New-Item -ItemType Directory -Force -Path $logDir | Out-Null }
        $line = '[{0}] {1}' -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $m
        Add-Content -Path $trace -Value $line -Encoding UTF8
    } catch { }
}

function Show-Msg([string]$Text, [string]$Title = 'Watch the Spire') {
    try {
        Add-Type -AssemblyName System.Windows.Forms
        [System.Windows.Forms.MessageBox]::Show(
            $Text, $Title, 'OK', 'Warning') | Out-Null
    } catch {
        Write-Host $Text
    }
}

# 端口能不能连上（400ms 超时，不卡界面）
function Test-SpirePort([int]$P) {
    $c = $null
    try {
        $c = New-Object System.Net.Sockets.TcpClient
        $iar = $c.BeginConnect('127.0.0.1', $P, $null, $null)
        if (-not $iar.AsyncWaitHandle.WaitOne(400)) { return $false }
        $c.EndConnect($iar) | Out-Null
        return $true
    } catch {
        return $false
    } finally {
        if ($c) { try { $c.Close() } catch { } }
    }
}

# 找「不弹黑框」的 Python。
# 顺序：环境变量 → 由 python.exe 探到的真实 pythonw → PATH 里的 pythonw / pyw
# → 常见安装目录 → 最后退回 python.exe（会有窗口，启动时用 Hidden 藏起来）。
function Get-PyHost {
    $cands = New-Object System.Collections.ArrayList
    $seen = @{}

    function Add-Cand([string]$Exe, [string[]]$Prefix) {
        if (-not $Exe) { return }
        $key = ($Exe + ' ' + ($Prefix -join ' ')).ToLower()
        if ($seen.ContainsKey($key)) { return }
        $seen[$key] = $true
        [void]$cands.Add([pscustomobject]@{ Exe = $Exe; Prefix = $Prefix })
    }

    if ($env:STS2MON_PYTHONW) { Add-Cand $env:STS2MON_PYTHONW @() }

    $py = Get-Command python.exe -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($py) {
        $real = $null
        try { $real = & $py.Source -c "import sys;print(sys.executable)" 2>$null } catch { }
        if ($real) {
            $real = ($real | Select-Object -First 1).ToString().Trim()
            if ($real -and (Test-Path $real)) {
                $pwReal = Join-Path (Split-Path $real) 'pythonw.exe'
                if (Test-Path $pwReal) { Add-Cand $pwReal @() }
            }
        }
    }

    $pw = Get-Command pythonw.exe -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($pw) { Add-Cand $pw.Source @() }
    $pyw = Get-Command pyw.exe -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($pyw) { Add-Cand $pyw.Source @('-3') }

    $globs = @(
        (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python3*\pythonw.exe'),
        (Join-Path $env:ProgramFiles 'Python3*\pythonw.exe'),
        'C:\Python3*\pythonw.exe'
    )
    foreach ($g in $globs) {
        Get-ChildItem $g -ErrorAction SilentlyContinue |
            Sort-Object FullName -Descending |
            ForEach-Object { Add-Cand $_.FullName @() }
    }

    if ($py) { Add-Cand $py.Source @() }

    # 注意：直接 return 会被 PowerShell 展开成多个对象；用逗号包一层保住数组语义
    return ,$cands
}

# 日志文件可能被上一次的进程占着（Windows 上重定向要求独占），
# 删不掉就换个带时间戳的名字，别让启动因为「日志重名」失败。
function Get-FreeLogBase([string]$Base) {
    try {
        $f = "$Base.log"
        if (Test-Path $f) { Remove-Item $f -Force -ErrorAction Stop }
        if (Test-Path "$Base.err.log") { Remove-Item "$Base.err.log" -Force -ErrorAction Stop }
        return $Base
    } catch {
        return ('{0}-{1}' -f $Base, (Get-Date -Format 'yyyyMMdd-HHmmss'))
    }
}

# 起一个后台进程：-u 关掉缓冲（日志能实时看到），stdout/stderr 各自落盘。
function Start-Hidden([object]$PyHost, [string[]]$PyArgs, [string]$LogBase) {
    $all = @($PyHost.Prefix) + @('-X', 'utf8', '-u') + $PyArgs
    return Start-Process -FilePath $PyHost.Exe -ArgumentList $all `
        -WorkingDirectory $Root -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput "$LogBase.log" `
        -RedirectStandardError "$LogBase.err.log"
}

$url = "http://127.0.0.1:$Port/"

if ($ShowLog) {
    # 直接打开日志目录：watch 的日志名可能带时间戳后缀（上一个进程还占着旧文件时），
    # 指到具体文件反而容易点空。
    if (-not (Test-Path $logDir)) { New-Item -ItemType Directory -Force -Path $logDir | Out-Null }
    $latest = Get-ChildItem -LiteralPath $logDir -Filter "watch-$Port*.log" -ErrorAction SilentlyContinue |
              Sort-Object LastWriteTime -Descending | Select-Object -First 1
    if ($latest) { Start-Process notepad.exe $latest.FullName } else { Start-Process explorer.exe $logDir }
    exit 0
}

try {
    if (Test-SpirePort $Port) {
        Trace "端口 $Port 已在运行，直接打开页面"
    } else {
        if (-not (Test-Path (Join-Path $Root 'sts2mon.cmd'))) {
            Trace "找不到项目目录: $Root"
            Show-Msg "找不到项目目录：`n$Root`n`n项目可能被移动或删除了。`n请把快捷方式重新指向新的位置。"
            exit 1
        }

        New-Item -ItemType Directory -Force -Path $logDir | Out-Null

        $hosts = Get-PyHost
        if ($hosts.Count -eq 0) {
            Trace '找不到 Python'
            Show-Msg ("找不到 Python。`n`n请安装 Python 3.10+ 并确保 py / pythonw 在 PATH 中。`n" +
                "下载: https://www.python.org/downloads/")
            exit 1
        }
        $py = $hosts[0]
        Trace ("用解释器: {0} {1}" -f $py.Exe, ($py.Prefix -join ' '))

        # 先补一次 ingest（把新打完的 .run 导进库），再起 watch。
        # serve 只开网页不采集，要实时数据必须用 watch。
        $ingest = Get-FreeLogBase (Join-Path $logDir "ingest-$Port")
        $p = Start-Hidden $py @('-m', 'sts2mon', 'ingest') $ingest
        Trace "ingest 已启动 pid=$($p.Id)"
        $p.WaitForExit(60000) | Out-Null
        $code = if ($p.HasExited) { $p.ExitCode } else { '超时' }
        if ($null -eq $code) { $code = '未知' }
        Trace "ingest 结束 exit=$code"
        $ingErr = "$ingest.err.log"
        if ((Test-Path $ingErr) -and (Get-Item $ingErr).Length -gt 0) {
            Trace "ingest 有错误输出，见 $ingErr"
        }

        $watchLog = Get-FreeLogBase $watchLog
        $w = Start-Hidden $py @('-m', 'sts2mon', 'watch', '--port', "$Port") $watchLog
        Trace "watch 已启动 pid=$($w.Id) 日志=$watchLog.log"

        $ready = $false
        for ($i = 0; $i -lt 90; $i++) {
            Start-Sleep -Milliseconds 500
            if ($w.HasExited) { break }
            if (Test-SpirePort $Port) { $ready = $true; break }
        }

        if (-not $ready) {
            $tail = ''
            $errFile = "$watchLog.err.log"
            if (Test-Path $errFile) {
                $tail = (Get-Content $errFile -Tail 15 -ErrorAction SilentlyContinue) -join "`n"
            }
            Trace ("启动失败 watch.HasExited={0} exit={1}" -f $w.HasExited,
                $(if ($w.HasExited) { $w.ExitCode } else { 'n/a' }))
            Show-Msg ("监控台没能在 45 秒内启动。`n`n" +
                "解释器: $($py.Exe)`n`n日志: $watchLog.log`n`n" +
                $(if ($tail) { "最近的报错：`n$tail`n`n" } else { '' }) +
                "也可以手动在项目目录运行（会弹窗口）：`n  sts2mon.cmd watch --port $Port")
            exit 1
        }
        Trace 'watch 已就绪'
    }
} catch {
    Trace ("异常: {0}" -f $_.Exception.Message)
    Show-Msg ("启动失败：`n$($_.Exception.Message)`n`n详细日志：`n$trace")
    exit 1
}

if (-not $NoOpen) { Start-Process $url }
exit 0
