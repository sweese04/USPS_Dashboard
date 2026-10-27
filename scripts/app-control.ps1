<#
    Start, stop, or check the ChallengeX dashboard as a background process.
    Normally called through start.bat / stop.bat in the project root.

    app-control.ps1 start [-Mock] [-NoLlm] [-Port 8050]
    app-control.ps1 stop
    app-control.ps1 status
    app-control.ps1 llm          # only make sure the local AI model server is up

    "start" first makes sure the local AI model server (Ollama) is reachable, unless
    -NoLlm is given or .env picks another AI_PROVIDER. That step never blocks the
    dashboard: if the model can't be reached, the app still starts and its AI
    buttons explain why.
#>
param(
    [Parameter(Mandatory = $true)][ValidateSet('start', 'stop', 'status', 'llm')][string]$Action,
    [switch]$Mock,
    [switch]$NoLlm,
    [int]$Port = $(if ($env:PORT) { [int]$env:PORT } else { 8050 })
)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$PidFile = Join-Path $Root 'app.pid'
$LogDir = Join-Path $Root 'logs'
$OutLog = Join-Path $LogDir 'app.out.log'
$ErrLog = Join-Path $LogDir 'app.err.log'
$Python = Join-Path $Root '.venv\Scripts\python.exe'
$Url = "http://localhost:$Port"
$HealthUrl = "http://127.0.0.1:$Port/healthz"
# start.bat may boot WSL in the background so Ollama's WSL service runs; that hidden
# wsl.exe keeps the distro alive and its PID is kept here so stop.bat can release it.
$LlmPidFile = Join-Path $Root 'ollama-wsl.pid'

function Get-Setting([string]$Name, [string]$Default) {
    # An environment variable, else a NAME=value line in .env, else the default.
    $value = [Environment]::GetEnvironmentVariable($Name)
    if ($value) { return $value }
    $envFile = Join-Path $Root '.env'
    if (Test-Path $envFile) {
        foreach ($line in Get-Content $envFile) {
            if ($line -match "^\s*$Name\s*=\s*(.*?)\s*$") { return $Matches[1].Trim('"', "'") }
        }
    }
    return $Default
}

function Test-Ollama([string]$BaseUrl) {
    # The installed model names, or $null if Ollama isn't answering.
    try {
        $tags = Invoke-RestMethod -Uri "$BaseUrl/api/tags" -TimeoutSec 3
        return @($tags.models | ForEach-Object { $_.name })
    } catch {
        return $null
    }
}

function Start-LocalLlm {
    # Make sure the local AI model server is reachable. Never fatal.
    $provider = (Get-Setting 'AI_PROVIDER' 'ollama').ToLower()
    if ($provider -ne 'ollama') {
        Write-Host "AI: provider is '$provider', so there's no local model to start."
        return
    }
    $baseUrl = (Get-Setting 'AI_BASE_URL' 'http://localhost:11434').TrimEnd('/')
    $local = $baseUrl -match '^https?://(localhost|127\.0\.0\.1)(:|/|$)'

    $models = Test-Ollama $baseUrl
    if ($null -ne $models) {
        Write-Host "AI: Ollama is ready at $baseUrl (models: $(if ($models) { $models -join ', ' } else { 'none yet; run ollama pull llama3' }))."
        return
    }
    if (-not $local) {
        Write-Host "AI: Ollama isn't answering at $baseUrl. The dashboard will start; AI write-ups wait until that server is up."
        return
    }

    $windowsOllama = Get-Command ollama.exe -ErrorAction SilentlyContinue
    if (-not $windowsOllama) {
        $candidate = Join-Path $env:LOCALAPPDATA 'Programs\Ollama\ollama.exe'
        if (Test-Path $candidate) { $windowsOllama = Get-Item $candidate }
    }
    if ($windowsOllama) {
        Write-Host "AI: starting Ollama for Windows ..." -NoNewline
        Start-Process -FilePath $windowsOllama.Source -ArgumentList 'serve' -WindowStyle Hidden | Out-Null
    } elseif (Get-Command wsl.exe -ErrorAction SilentlyContinue) {
        # Ollama installed in WSL runs as a systemd service that starts with the distro. Boot the
        # distro and keep it alive with a hidden, idle process (it does nothing but sleep).
        & wsl.exe -e sh -c 'command -v ollama >/dev/null' 2>$null
        if ($LASTEXITCODE -ne 0) {
            Write-Host "AI: Ollama isn't installed (in Windows or WSL). See README > Local AI model. The dashboard will start without it."
            return
        }
        Write-Host "AI: starting WSL so its Ollama service runs ..." -NoNewline
        # Launched through WMI like the dashboard, so it outlives this window and the terminal that ran start.bat.
        $startup = New-CimInstance -ClassName Win32_ProcessStartup -ClientOnly -Property @{ ShowWindow = [uint16]0 }
        $result = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{
            CommandLine = 'wsl.exe -e sh -c "exec sleep infinity"'; CurrentDirectory = $Root; ProcessStartupInformation = $startup
        }
        if ($result.ReturnValue -eq 0) {
            $keeper = Get-Process -Id $result.ProcessId
            "$($keeper.Id) $($keeper.StartTime.Ticks)" | Set-Content $LlmPidFile
        }
    } else {
        Write-Host "AI: Ollama isn't installed. See README > Local AI model. The dashboard will start without it."
        return
    }

    $deadline = (Get-Date).AddSeconds(40)
    while ((Get-Date) -lt $deadline) {
        $models = Test-Ollama $baseUrl
        if ($null -ne $models) {
            Write-Host " ready (models: $(if ($models) { $models -join ', ' } else { 'none yet; run ollama pull llama3' }))."
            return
        }
        Start-Sleep -Seconds 1
        Write-Host '.' -NoNewline
    }
    Write-Host " not answering at $baseUrl after 40s."
    if (-not $windowsOllama) {
        Write-Host "  If Ollama runs in WSL, Windows reaches it through WSL's localhost relay. Run 'wsl --shutdown',"
        Write-Host "  then start.bat again. The dashboard will start; AI write-ups wait until Ollama answers."
    }
}

function Stop-LocalLlm {
    # Release the hidden WSL session start.bat opened (Ollama's own service settings are untouched).
    if (-not (Test-Path $LlmPidFile)) { return }
    $saved = (Get-Content $LlmPidFile -Raw).Trim() -split '\s+'
    $keeper = Get-Process -Id ([int]$saved[0]) -ErrorAction SilentlyContinue
    if ($keeper -and $saved.Count -ge 2 -and $keeper.StartTime.Ticks -eq [long]$saved[1]) {
        Stop-Process -Id $keeper.Id -Force
        Write-Host 'Released the background WSL session used for the local AI model.'
    }
    Remove-Item $LlmPidFile -Force -ErrorAction SilentlyContinue
}

function Get-AppProcess {
    # The process recorded in app.pid, or $null (cleaning up a stale file).
    if (-not (Test-Path $PidFile)) { return $null }
    # app.pid holds "<pid> <port> <start-time ticks>"; the start time guards against PID reuse.
    $saved = (Get-Content $PidFile -Raw).Trim() -split '\s+'
    $proc = Get-Process -Id ([int]$saved[0]) -ErrorAction SilentlyContinue
    if ($proc -and $saved.Count -ge 3 -and $proc.StartTime.Ticks -eq [long]$saved[2]) { return $proc }
    Remove-Item $PidFile -Force
    return $null
}

function Get-PortOwner {
    $conn = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($conn) { return Get-Process -Id $conn.OwningProcess -ErrorAction SilentlyContinue }
    return $null
}

function Start-App {
    if (-not $NoLlm) { Start-LocalLlm }
    $running = Get-AppProcess
    if ($running) {
        Write-Host "Already running (PID $($running.Id)). Run stop.bat first to restart."
        return
    }
    if (-not (Test-Path $Python)) {
        Write-Host "Virtual environment not found at .venv. Create it with:"
        Write-Host "  python -m venv .venv"
        Write-Host "  .venv\Scripts\pip install -r requirements.txt"
        exit 1
    }
    $owner = Get-PortOwner
    if ($owner) {
        Write-Host "Port $Port is already in use by $($owner.ProcessName) (PID $($owner.Id))."
        Write-Host "Stop it, or choose another port: set PORT=8060 then run start.bat"
        exit 1
    }

    New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
    $envVars = "set PORT=$Port&& set USE_MOCK_DB=$(if ($Mock) { 'true' } else { 'false' })&& "
    $command = "cmd.exe /c `"$envVars`"$Python`" app.py 1>`"$OutLog`" 2>`"$ErrLog`"`""

    # Launch through WMI so the server is fully detached: it inherits no handles from this
    # terminal and keeps running after the window that ran start.bat is closed.
    $startup = New-CimInstance -ClassName Win32_ProcessStartup -ClientOnly -Property @{ ShowWindow = [uint16]0 }
    $result = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{
        CommandLine = $command; CurrentDirectory = $Root; ProcessStartupInformation = $startup
    }
    if ($result.ReturnValue -ne 0) {
        Write-Host "Could not launch the app (Win32_Process.Create returned $($result.ReturnValue))."
        exit 1
    }
    $proc = Get-Process -Id $result.ProcessId
    "$($proc.Id) $Port $($proc.StartTime.Ticks)" | Set-Content $PidFile

    $mode = if ($Mock) { 'mock' } else { 'live' }
    Write-Host "Starting ChallengeX Analytics ($mode data) on port $Port ..." -NoNewline
    $deadline = (Get-Date).AddSeconds(45)
    while ((Get-Date) -lt $deadline) {
        if (-not (Get-Process -Id $proc.Id -ErrorAction SilentlyContinue)) {
            Write-Host " failed."
            Write-Host "Last lines of $ErrLog :"
            Get-Content $ErrLog -Tail 20 | ForEach-Object { Write-Host "  $_" }
            Remove-Item $PidFile -Force -ErrorAction SilentlyContinue
            exit 1
        }
        try {
            Invoke-WebRequest -UseBasicParsing -TimeoutSec 5 $HealthUrl | Out-Null
            Write-Host " ready."
            Write-Host "  URL:  $Url"
            Write-Host "  PID:  $($proc.Id)"
            Write-Host "  Logs: logs\"
            return
        } catch {
            Start-Sleep -Milliseconds 500
            Write-Host '.' -NoNewline
        }
    }
    Write-Host " still starting after 45s; check $ErrLog"
}

function Stop-App {
    $stopped = $false
    $proc = Get-AppProcess
    if ($proc) {
        # /T kills the whole tree: cmd.exe -> venv python.exe launcher -> the real interpreter.
        taskkill.exe /PID $proc.Id /T /F | Out-Null
        $stopped = $true
    }
    Remove-Item $PidFile -Force -ErrorAction SilentlyContinue

    # Catch an orphaned interpreter still holding the port (only if it's Python).
    $owner = Get-PortOwner
    if ($owner -and $owner.ProcessName -like 'python*') {
        taskkill.exe /PID $owner.Id /T /F | Out-Null
        $stopped = $true
    } elseif ($owner) {
        Write-Host "Port $Port is held by $($owner.ProcessName) (PID $($owner.Id)), which isn't this app; left it alone."
    }

    if ($stopped) { Write-Host 'ChallengeX Analytics stopped.' } else { Write-Host 'ChallengeX Analytics is not running.' }
    Stop-LocalLlm
}

function Show-Status {
    $proc = Get-AppProcess
    if ($proc) { Write-Host "Running (PID $($proc.Id)) at $Url" } else { Write-Host 'Not running.' }
}

switch ($Action) {
    'start' { Start-App }
    'stop' { Stop-App }
    'status' { Show-Status }
    'llm' { Start-LocalLlm }
}
