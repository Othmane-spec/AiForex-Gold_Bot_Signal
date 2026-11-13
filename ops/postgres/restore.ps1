[CmdletBinding(SupportsShouldProcess = $true)]
param(
    [Parameter(Mandatory = $true)]
    [string]$DatabaseUrl,
    [Parameter(Mandatory = $true)]
    [string]$BackupFile,
    [string]$PgRestoreExecutable = "pg_restore"
)

$ErrorActionPreference = "Stop"
$resolvedBackup = [System.IO.Path]::GetFullPath($BackupFile)
if (-not (Test-Path -LiteralPath $resolvedBackup -PathType Leaf)) {
    throw "Backup file does not exist: $resolvedBackup"
}

if ($PSCmdlet.ShouldProcess($DatabaseUrl, "restore $resolvedBackup")) {
    & $PgRestoreExecutable `
        --dbname=$DatabaseUrl `
        --clean `
        --if-exists `
        --no-owner `
        --no-privileges `
        $resolvedBackup
    if ($LASTEXITCODE -ne 0) {
        throw "pg_restore failed with exit code $LASTEXITCODE"
    }
    Write-Output "Restore completed from: $resolvedBackup"
}
