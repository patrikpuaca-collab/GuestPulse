param([string]$Container = "guestpulse-n8n")
$ErrorActionPreference = "Stop"
Write-Host "Importing GuestPulse workflows into container '$Container'..." -ForegroundColor Cyan
foreach ($workflow in @("guestpulse_error_handler.json", "guestpulse_main.json", "guestpulse_ollama_enrichment_optional.json")) {
  docker exec -u node $Container n8n import:workflow --input="/workspace/workflows/$workflow"
  if ($LASTEXITCODE -ne 0) { throw "Import failed: $workflow" }
}
Write-Host "Done! Open http://localhost:5678 to attach credentials and publish GuestPulse Main." -ForegroundColor Green
