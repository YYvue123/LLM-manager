$ErrorActionPreference = "Stop"

$CodexDir = Join-Path $env:USERPROFILE ".codex"
$ConfigPath = Join-Path $CodexDir "config.toml"
$SkillsSource = Join-Path $PSScriptRoot "skills"
$SkillsTarget = Join-Path $CodexDir "skills"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$FrontendPath = Join-Path $RepoRoot "frontend"

if (-not (Test-Path $SkillsSource)) {
  throw "Skills source directory not found: $SkillsSource"
}

New-Item -ItemType Directory -Force -Path $CodexDir | Out-Null
New-Item -ItemType Directory -Force -Path $SkillsTarget | Out-Null

Get-ChildItem -Path $SkillsSource -Directory | ForEach-Object {
  $target = Join-Path $SkillsTarget $_.Name
  if (Test-Path $target) {
    Remove-Item -LiteralPath $target -Recurse -Force
  }
  Copy-Item -LiteralPath $_.FullName -Destination $target -Recurse
}

if (-not (Test-Path $ConfigPath)) {
  New-Item -ItemType File -Path $ConfigPath | Out-Null
}

$backup = "$ConfigPath.bak-$(Get-Date -Format 'yyyyMMdd-HHmmss')"
Copy-Item -LiteralPath $ConfigPath -Destination $backup

$config = Get-Content -LiteralPath $ConfigPath -Raw -Encoding utf8
$begin = "# BEGIN llm-manager playwright-test MCP"
$end = "# END llm-manager playwright-test MCP"
$markerPattern = "(?s)\r?\n?# BEGIN llm-manager playwright-test MCP.*?# END llm-manager playwright-test MCP\r?\n?"
$config = [regex]::Replace($config, $markerPattern, "`r`n")
$legacyPattern = "(?ms)^\[mcp_servers\.""playwright-test""\]\s*.*?(?=^\[|\z)"
$config = [regex]::Replace($config, $legacyPattern, "")

$arg = "cd /d $FrontendPath && npx playwright run-test-mcp-server"
$argToml = $arg.Replace("\", "\\").Replace('"', '\"')

$block = @"

$begin
[mcp_servers."playwright-test"]
command = "cmd"
args = ["/c", "$argToml"]
startup_timeout_sec = 120
$end
"@

Set-Content -LiteralPath $ConfigPath -Value ($config.TrimEnd() + $block + "`r`n") -Encoding utf8

Write-Host "Installed Codex skills from: $SkillsSource"
Write-Host "Updated Codex config: $ConfigPath"
Write-Host "Backup written to: $backup"
Write-Host "Restart Codex or open a new thread to load the new skills and MCP server."
