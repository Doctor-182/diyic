# run.ps1 - VRChat 实时同传启动器：设置环境、记录启动日志、等待后端就绪后开浏览器、崩溃自动重启
# 由 run.bat 以纯 ASCII 外壳调用；本文件保存为 UTF-8 with BOM，中文注释不会乱码

$ErrorActionPreference = 'Continue'

# 仓库根目录：本文件在 scripts\ 下，上一级就是仓库根
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

# 控制台和管道都按 UTF-8 处理，Python 输出的中文才能正确写进日志和终端
try {
    [Console]::OutputEncoding = [System.Text.UTF8Encoding]::new()
    $OutputEncoding = [System.Text.UTF8Encoding]::new()
} catch {
}

# 日志目录：优先 VRDUB_HOME，其次 LOCALAPPDATA，不写死绝对路径
if ($env:VRDUB_HOME) {
    $vrdubHome = $env:VRDUB_HOME
} elseif ($env:LOCALAPPDATA) {
    $vrdubHome = Join-Path $env:LOCALAPPDATA 'VRDub'
} else {
    $vrdubHome = Join-Path $env:USERPROFILE 'AppData\Local\VRDub'
}
$vrdubHome = [System.IO.Path]::GetFullPath($vrdubHome)
$logDir = Join-Path $vrdubHome 'logs'
try {
    New-Item -ItemType Directory -Force -Path $logDir -ErrorAction Stop | Out-Null
} catch {
    Write-Warning "日志目录创建失败：$logDir（$($_.Exception.Message)）"
}

# 每次启动一个日志文件：run_log_年_月_日_时_分_秒_Unix时间戳.log
$stamp = Get-Date
try {
    $unix = [DateTimeOffset]::Now.ToUnixTimeSeconds()
} catch {
    $unix = [int](Get-Date -UFormat %s)
}
$logBase = 'run_log_{0}_{1}' -f $stamp.ToString('yyyy_MM_dd_HH_mm_ss'), $unix
$logFile = Join-Path $logDir ($logBase + '.log')
$n = 1
while (Test-Path $logFile) {
    $logFile = Join-Path $logDir ('{0}_{1}.log' -f $logBase, $n)
    $n++
}
$script:LogFile = $logFile
$script:LogEnabled = $true

# 先试写一次，目录不可写就只保留终端输出，避免后面每行都刷错误
try {
    Add-Content -LiteralPath $script:LogFile -Value "" -Encoding utf8 -ErrorAction Stop
} catch {
    $script:LogEnabled = $false
    Write-Warning "启动日志写不进 $script:LogFile：$($_.Exception.Message)"
}

# 同时写终端和文件：终端用 Write-Host，文件用 Add-Content
function Write-Log {
    param([string]$Message = '')
    Write-Host $Message
    if (-not $script:LogEnabled) {
        return
    }
    try {
        Add-Content -LiteralPath $script:LogFile -Value $Message -Encoding utf8 -ErrorAction Stop
    } catch {
        $script:LogEnabled = $false
        Write-Warning "启动日志写入失败，后续只显示终端：$($_.Exception.Message)"
    }
}

$logWhere = if ($script:LogEnabled) { $script:LogFile } else { "$script:LogFile（写入失败，仅终端）" }

# Python interpreter: VRDUB_PY -> python.exe on PATH -> legacy conda env.
# Kept ASCII-only on purpose: Windows PowerShell 5.1 decodes BOM-less UTF-8 as ANSI,
# so non-ASCII text in this block would break the quoting on other machines.
$py = $null
$cands = @()
if ($env:VRDUB_PY) { $cands += $env:VRDUB_PY }
$onPath = (Get-Command python.exe -ErrorAction SilentlyContinue).Source
if ($onPath -and $onPath -notlike '*WindowsApps*') { $cands += $onPath }
$cands += 'C:\ProgramData\miniconda3\envs\work-vrc-diyic\python.exe'
foreach ($c in $cands) {
    if ($c -and (Test-Path -LiteralPath $c)) { $py = $c; break }
}
if (-not $py) {
    Write-Log ""
    Write-Log "  [x] No Python interpreter found."
    Write-Log "      Install Python 3.11+ or set VRDUB_PY to python.exe."
    Write-Log ""
    exit 1
}
Write-Log "  - Python: $py"

# Dependencies: project root + bundled .pylibs (portable build), then the interpreter's own site-packages
$pp = @($root)
$pylibs = Join-Path $root '.pylibs'
if (Test-Path -LiteralPath $pylibs) { $pp += $pylibs }
$env:PYTHONPATH = ($pp -join ';')
$env:PYTHONIOENCODING = 'utf-8'
$env:PYTHONUNBUFFERED = '1'
$env:VRDUB_ROOT = $root
$env:VRDUB_PARENT_WATCH = '1'

# 已经在跑：只把浏览器指过去，不再启动第二份
$listening = Get-NetTCPConnection -LocalPort 8899 -State Listen -ErrorAction SilentlyContinue
if ($listening) {
    Write-Log "已经有一个 vrdub 在跑：http://127.0.0.1:8899/（日志 $logFile）"
    if ($args -notcontains 'nobrowser') {
        try {
            Start-Process 'http://127.0.0.1:8899/'
            Write-Log "已打开浏览器"
        } catch {
            Write-Log "打开浏览器失败：$($_.Exception.Message)"
        }
    }
    exit 0
}

# 启动横幅：配置目录与日志目录都打印出来
Write-Log "============================================"
Write-Log "  VRChat 实时同传 · 控制台 http://127.0.0.1:8899/"
Write-Log "  启动时间：$($stamp.ToString('yyyy-MM-dd HH:mm:ss'))"
Write-Log "  关掉这个窗口就会停止。Ctrl+C 也一样。"
Write-Log "  后端崩了会自动重启（最多连续 20 次），控制台会自动重连。"
Write-Log "  - 配置目录：$vrdubHome\config\"
Write-Log "  - 日志目录：$vrdubHome\out\  （主日志 srv.log）"
Write-Log "  本次日志文件：$logWhere"
Write-Log "============================================"

# 后端就绪后再开浏览器：后台轮询 /api/health，确认 200 再打开
if ($args -notcontains 'nobrowser') {
    try {
        Start-Job -ScriptBlock {
            $u = 'http://127.0.0.1:8899/api/health'
            for ($i = 0; $i -lt 240; $i++) {
                try {
                    $r = Invoke-WebRequest -UseBasicParsing -Uri $u -TimeoutSec 1
                    if ($r.StatusCode -eq 200) {
                        Start-Process 'http://127.0.0.1:8899/'
                        break
                    }
                } catch {
                }
                Start-Sleep -Milliseconds 500
            }
        } | Out-Null
        Write-Log "浏览器等待已启动：/api/health 返回 200 后自动打开"
    } catch {
        Write-Log "浏览器等待启动失败：$($_.Exception.Message)"
    }
} else {
    Write-Log "nobrowser：不自动打开浏览器"
}

# 看门狗循环：正常退出就结束，非 0 退出等 2 秒重启
# 浏览器由启动器统一打开；--no-web 防止 vrdub.app 自己再开一次
$try = 0
while ($true) {
    $try++
    Write-Log ""
    Write-Log "启动后端（第 $try 次）：$py -m vrdub.app --no-web"

    & $py -m vrdub.app --no-web 2>&1 | ForEach-Object {
        $line = if ($_ -is [System.Management.Automation.ErrorRecord]) {
            $_.ToString()
        } else {
            [string]$_
        }
        Write-Log $line
    }

    $rc = $LASTEXITCODE
    if ($null -eq $rc) {
        $rc = 1
    }
    Write-Log "后端退出 rc=$rc"

    if ($rc -eq 0) {
        break
    }

    Write-Log "[后端退出 rc=$rc] 2 秒后自动重启（第 $try 次）…"
    if ($try -ge 20) {
        Write-Log "[连续崩了 20 次，停下来] 主日志在 $vrdubHome\out\srv.log"
        Write-Log "先跑 scripts\检查环境.bat（结果写 $vrdubHome\out\selftest.md）。"
        Write-Log "按 Enter 退出"
        [void](Read-Host)
        break
    }
    Start-Sleep -Seconds 2
}

Write-Log "启动器结束（日志 $logFile）"
