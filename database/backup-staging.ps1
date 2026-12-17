# Controlled staging backup using PostgreSQL 17 client tools, pg_service.conf, and pgpass.conf.
# Never passes database passwords or connection secrets in command-line arguments or logs.
[CmdletBinding()]
param(
    [string]$BackupDirectory = (Join-Path $env:LOCALAPPDATA "ClientMindAI\backups\staging")
)
$ErrorActionPreference = "Stop"

# Resolve PostgreSQL 17 client binaries (PATH or default Windows install location)
$pg17Bin = "C:\Program Files\PostgreSQL\17\bin"
if (Test-Path $pg17Bin) {
    $env:PATH = "$pg17Bin;$env:PATH"
}
foreach ($tool in "psql", "pg_dump", "pg_restore") {
    if (!(Get-Command $tool -ErrorAction SilentlyContinue)) {
        throw "Missing PostgreSQL tool $tool"
    }
}
$dumpVer = (& pg_dump --version) 2>$null
if ($dumpVer -notmatch "\b17\.") {
    throw "PostgreSQL 17 pg_dump is required (found: $dumpVer)"
}

if (-not $env:PGSERVICEFILE) {
    $defaultServiceFile = Join-Path $env:APPDATA "postgresql\pg_service.conf"
    if (!(Test-Path $defaultServiceFile)) {
        throw "Missing pg_service.conf at $defaultServiceFile"
    }
    $env:PGSERVICEFILE = $defaultServiceFile
}

$serviceText = Get-Content -LiteralPath $env:PGSERVICEFILE -Raw
if ($serviceText -match "<SUPAVISOR_POOLER_HOST>") {
    throw "Configure the real Session Pooler host in pg_service.conf before running backup."
}

if (!(Test-Path -LiteralPath $BackupDirectory)) {
    New-Item -ItemType Directory -Force -Path $BackupDirectory | Out-Null
}
$destination = (Resolve-Path -LiteralPath $BackupDirectory).Path
$root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
if ($destination.StartsWith($root, [StringComparison]::OrdinalIgnoreCase)) {
    throw "Choose a private directory outside the repository"
}

$stamp = (Get-Date).ToUniversalTime().ToString("yyyyMMddTHHmmssZ")
$shortId = [guid]::NewGuid().ToString("N").Substring(0, 8)
$baseName = "clientmind-staging-$stamp-$shortId"
$file = Join-Path $destination "$baseName.dump"
$hashFile = "$file.sha256"
$logFile = "$file.log"

$logLines = [System.Collections.Generic.List[string]]::new()
$logLines.Add("timestamp_utc=$stamp")
$logLines.Add("service_name=clientmind_staging")
$logLines.Add("ssl_mode=verify-full")
$logLines.Add("pg_dump_version=$dumpVer")
$logLines.Add("backup_file=$baseName.dump")

$source = "service=clientmind_staging sslmode=verify-full"
$info = & psql -X -w -d $source -c "\conninfo" 2>$null
if ($LASTEXITCODE -ne 0 -or ($info -join " ") -notmatch "db\.pekzbvylferbhtnpaysu\.supabase\.co|postgres\.pekzbvylferbhtnpaysu\b") {
    $logLines.Add("status=FAILED_TARGET_VERIFICATION")
    $logLines | Set-Content -LiteralPath $logFile -Encoding UTF8
    throw "Unable to confirm staging target pekzbvylferbhtnpaysu. No backup started."
}

& pg_dump -w -Fc --file=$file --dbname=$source 2>$null
if ($LASTEXITCODE -ne 0) {
    if (Test-Path -LiteralPath $file) { Remove-Item -LiteralPath $file -Force }
    $logLines.Add("status=FAILED_PG_DUMP")
    $logLines | Set-Content -LiteralPath $logFile -Encoding UTF8
    throw "Backup failed. Partial archive removed."
}

$toc = & pg_restore --list $file 2>$null
if ($LASTEXITCODE -ne 0) {
    $logLines.Add("status=FAILED_ARCHIVE_LIST")
    $logLines | Set-Content -LiteralPath $logFile -Encoding UTF8
    throw "Archive list verification failed."
}

$sha = (Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash.ToLowerInvariant()
"$sha  $baseName.dump" | Set-Content -LiteralPath $hashFile -Encoding Ascii
$bytes = (Get-Item -LiteralPath $file).Length
$tocCount = ($toc | Where-Object { $_ -and -not $_.StartsWith(";") }).Count

$logLines.Add("archive_bytes=$bytes")
$logLines.Add("toc_entries=$tocCount")
$logLines.Add("sha256=$sha")
$logLines.Add("status=VERIFIED")
$logLines | Set-Content -LiteralPath $logFile -Encoding UTF8

Write-Output "Backup verified: $file (sha256=$sha, toc_entries=$tocCount). Remember to export Storage objects separately."
