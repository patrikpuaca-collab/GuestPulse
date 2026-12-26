<#
.SYNOPSIS
  Diagnoses and safely restarts Docker Desktop + WSL 2 on Windows when
  the Docker CLI cannot reach the engine (e.g., dockerDesktopLinuxEngine pipe missing).
.USAGE
  Run in PowerShell (Run as Administrator if restarting WslService / com.docker.service):
    .\scripts\windows_fix_docker.ps1
  Add -RestartStack to also run `docker compose up -d` once the engine responds.
#>
param(
  [switch]$RestartStack
)

$ErrorActionPreference = "Continue"
Write-Host "=== GuestPulse Windows Docker Diagnostic ===" -ForegroundColor Cyan

# 1. Check stale DOCKER_HOST env var
$dockerHost = [Environment]::GetEnvironmentVariable("DOCKER_HOST", "Process")
$dockerHostUser = [Environment]::GetEnvironmentVariable("DOCKER_HOST", "User")
$dockerHostMachine = [Environment]::GetEnvironmentVariable("DOCKER_HOST", "Machine")
Write-Host "DOCKER_HOST (Process/User/Machine): '$dockerHost' / '$dockerHostUser' / '$dockerHostMachine'"
if ($dockerHost -or $dockerHostUser -or $dockerHostMachine) {
  Write-Warning "A DOCKER_HOST variable is set. Stale TCP/socket overrides can break Docker Desktop contexts."
}

# 2. Check Docker CLI version & context
docker version 2>&1 | Out-Host
docker context ls 2>&1 | Out-Host

# 3. Check WSL status & distros
Write-Host "`n--- WSL Status ---" -ForegroundColor Yellow
wsl.exe --status 2>&1 | Out-Host
wsl.exe -l -v 2>&1 | Out-Host

# 4. Quick probe before restarting anything
$info = docker info 2>&1
if ($LASTEXITCODE -eq 0) {
  Write-Host "`nDocker Engine is already reachable!" -ForegroundColor Green
} else {
  Write-Warning "`nDocker Engine unreachable. Starting safe recovery sequence..."

  # Switch back to desktop-linux context if it exists
  $contexts = docker context ls --format "{{.Name}}" 2>$null
  if ($contexts -contains "desktop-linux") {
    Write-Host "Ensuring docker context = desktop-linux..."
    docker context use desktop-linux | Out-Host
  }

  # Stop hung Docker processes
  Write-Host "Stopping existing Docker Desktop processes..."
  foreach ($proc in @("Docker Desktop.exe", "com.docker.backend.exe", "com.docker.service")) {
    taskkill /F /IM $proc 2>$null | Out-Null
  }

  # Update and cleanly shut down WSL2
  Write-Host "Running wsl --shutdown..."
  wsl.exe --shutdown 2>&1 | Out-Host

  # Optional: restart WslService if elevated
  $isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
  if ($isAdmin) {
    Write-Host "Restarting WslService (Admin detected)..."
    Restart-Service WslService -ErrorAction SilentlyContinue
  } else {
    Write-Host "Not running as Admin; skipping Restart-Service WslService."
  }

  # Launch Docker Desktop directly
  $ddPath = "C:\Program Files\Docker\Docker\Docker Desktop.exe"
  if (Test-Path $ddPath) {
    Write-Host "Starting Docker Desktop..."
    Start-Process -FilePath $ddPath
    Write-Host "Waiting up to 90 seconds for Docker Engine API..."
    for ($i = 1; $i -le 18; $i++) {
      Start-Sleep -Seconds 5
      docker info *> $null
      if ($LASTEXITCODE -eq 0) {
        Write-Host "Docker Engine is UP after $($i * 5)s!" -ForegroundColor Green
        break
      }
      Write-Host "  still waiting... ($($i * 5)s)"
    }
  } else {
    Write-Error "Docker Desktop executable not found at $ddPath"
    exit 1
  }
}

docker info *> $null
if ($LASTEXITCODE -ne 0) {
  Write-Error "Docker Engine still unreachable. Check Docker Desktop UI -> Troubleshoot -> Logs, verify Windows BIOS virtualization (SVM Mode on AM4/B450), and run 'wsl --update'."
  exit 1
}

if ($RestartStack) {
  Write-Host "`nStarting GuestPulse local Docker Compose stack..." -ForegroundColor Cyan
  docker compose up -d
  docker compose ps
}
