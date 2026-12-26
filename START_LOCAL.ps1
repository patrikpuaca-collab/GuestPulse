# Local development only. No paid services, no AI download, no volume deletion.
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
function Invoke-Docker {
  & docker @args
  if ($LASTEXITCODE -ne 0) { throw "Docker command failed: $($args -join ' ')" }
}
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
  throw 'Docker CLI is not available. Install Docker Desktop and open a new PowerShell window.'
}
& docker info *> $null
if ($LASTEXITCODE -ne 0) {
  $desktop = Join-Path $env:ProgramFiles 'Docker\Docker\Docker Desktop.exe'
  if (-not (Test-Path $desktop)) { throw 'Open Docker Desktop manually.' }
  Start-Process $desktop
  Write-Host 'Waiting for Docker Desktop. Complete any sign-in or setup prompts if necessary.'
  $ready = $false
  for ($i = 0; $i -lt 36; $i++) {
    Start-Sleep -Seconds 5
    & docker info *> $null
    if ($LASTEXITCODE -eq 0) { $ready = $true; break }
  }
  if (-not $ready) { throw 'Docker engine is still unavailable. Send the Docker Desktop error message; no volumes were changed.' }
}
if (-not (Test-Path '.env')) {
  $contents = Get-Content '.env.example' -Raw
  $placeholders = @('REPLACE_WITH_STRONG_SUPERUSER_PASSWORD','REPLACE_WITH_STRONG_N8N_DB_PASSWORD','REPLACE_WITH_STRONG_GUESTPULSE_APP_PASSWORD','REPLACE_WITH_RANDOM_64_CHAR_HEX_KEY','REPLACE_WITH_WEBHOOK_HEADER_TOKEN')
  foreach ($placeholder in $placeholders) {
    $secret = [guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N')
    $contents = $contents.Replace($placeholder, $secret)
  }
  [IO.File]::WriteAllText((Join-Path $PSScriptRoot '.env'), $contents, [Text.UTF8Encoding]::new($false))
  Write-Host 'Created local .env. Keep it private.'
}
if ((Get-Content '.env' -Raw) -match '(?m)^\w+=REPLACE_WITH_') {
  throw 'Your existing .env contains unresolved placeholders. Update it privately before startup.'
}
Invoke-Docker compose config --quiet
Invoke-Docker compose up -d postgres mailpit n8n
Invoke-Docker compose ps
Write-Host 'Open http://localhost:5678 after n8n starts. Keep workflows inactive until credentials and Mailpit are configured.'
Write-Host 'Mailpit is at http://localhost:8025. No optional AI service was started.'
