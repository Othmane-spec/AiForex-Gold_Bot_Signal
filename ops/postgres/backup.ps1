[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$DatabaseUrl,
    [Parameter(Mandatory = $true)]
    [string]$BackupDirectory,
    [ValidateRange(1, 3650)]
    [int]$RetentionDays = 30,
    [string]$PgDumpExecutable = "pg_dump"
)

$ErrorActionPreference = "Stop"
$resolvedDirectory = [System.IO.Path]::GetFullPath($BackupDirectory)
New-Item -ItemType Directory -Force -Path $resolvedDirectory | Out-Null
$timestamp = (Get-Date).ToUniversalTime().ToString("yyyyMMddTHHmmssZ")
$backupPath = Join-Path $resolvedDirectory "ai-forex-gold-$timestamp.dump"

& $PgDumpExecutable `
    --dbname=$DatabaseUrl `
    --format=custom `
    --file=$backupPath `
    --no-owner `
    --no-privileges
if ($LASTEXITCODE -ne 0) {
    throw "pg_dump failed with exit code $LASTEXITCODE"
}

Get-ChildItem -LiteralPath $resolvedDirectory -Filter "*.dump" -File |
    Where-Object { $_.LastWriteTimeUtc -lt (Get-Date).ToUniversalTime().AddDays(-$RetentionDays) } |
    Remove-Item -Force

Write-Output "Backup created: $backupPath"
