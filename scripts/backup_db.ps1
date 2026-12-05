<#
.SYNOPSIS
    SongNhat Copilot -- PostgreSQL Database Backup (Windows PowerShell)
.DESCRIPTION
    CRM-80 / OPS-04: RPO < 24h.
    - Dump PostgreSQL bang pg_dump -Fc (custom format, compress=9) an toan binary qua docker cp.
    - Xac minh file dump bang pg_restore --list.
    - Tao checksum SHA256 (.dump.sha256) tuong thich voi ban .sh.
    - Xuat snapshot bang deletion_ledgers (.ledger.csv) neu ton tai.
    - Don dep backup cu hon RetentionDays (mac dinh 7 ngay).
.EXAMPLE
    .\scripts\backup_db.ps1
#>
[CmdletBinding()]
param(
    [string]$PostgresContainer = "",
    [string]$PostgresUser = "",
    [string]$PostgresDb = "",
    [string]$BackupDir = "",
    [int]$RetentionDays = 0,
    [string]$DatabaseUrl = "",
    [string]$PgHost = "",
    [int]$PgPort = 0,
    [switch]$SkipLedgerSnapshot
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

try {
    [Console]::OutputEncoding = [System.Text.Encoding]::UTF8
    $OutputEncoding = [System.Text.Encoding]::UTF8
} catch {
}

# --------------- Configuration ---------------
$ExplicitContainer = if ($PostgresContainer) { $PostgresContainer } elseif ($env:POSTGRES_CONTAINER) { $env:POSTGRES_CONTAINER } else { "" }
$ResolvedContainer = if ($ExplicitContainer) { $ExplicitContainer } else { "songnhat-db" }
$ResolvedUser = if ($PostgresUser) { $PostgresUser } elseif ($env:POSTGRES_USER) { $env:POSTGRES_USER } else { "songnhat" }
$ResolvedDb = if ($PostgresDb) { $PostgresDb } elseif ($env:POSTGRES_DB) { $env:POSTGRES_DB } else { "songnhat_copilot" }
$ResolvedBackupDir = if ($BackupDir) { $BackupDir } elseif ($env:BACKUP_DIR) { $env:BACKUP_DIR } else { "./backups" }
$ResolvedRetentionDays = if ($RetentionDays -gt 0) { $RetentionDays } elseif ($env:RETENTION_DAYS) { [int]$env:RETENTION_DAYS } else { 7 }
$ResolvedDatabaseUrl = if ($DatabaseUrl) { $DatabaseUrl } elseif ($env:DATABASE_URL) { $env:DATABASE_URL } else { "" }
$ResolvedPgHost = if ($PgHost) { $PgHost } elseif ($env:PGHOST) { $env:PGHOST } else { "" }
$ResolvedPgPort = if ($PgPort -gt 0) { $PgPort } elseif ($env:PGPORT) { [int]$env:PGPORT } else { 5432 }

$ExportLedgerSnapshot = -not $SkipLedgerSnapshot.IsPresent
if ($env:EXPORT_LEDGER_SNAPSHOT -and $env:EXPORT_LEDGER_SNAPSHOT.ToLowerInvariant() -eq "false") {
    $ExportLedgerSnapshot = $false
}

# --------------- Helpers ---------------
function Write-Log {
    param([string]$Message)
    $ts = (Get-Date).ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ssZ")
    Write-Output "[$ts] $Message"
}

function Fail-Script {
    param([string]$Message)
    Write-Log "ERROR: $Message"
    exit 1
}

function Write-Utf8NoBom {
    param([string]$Path, [string]$Content)
    $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($Path, $Content, $utf8NoBom)
}

function Invoke-Native {
    param(
        [string]$Command,
        [string[]]$Arguments
    )
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        $output = & $Command @Arguments 2>&1
        $rc = $LASTEXITCODE
        $lines = @()
        if ($null -ne $output) {
            foreach ($item in $output) {
                if ($null -ne $item) {
                    $lines += $item.ToString()
                }
            }
        }
        return @{
            ExitCode = $rc
            Output   = ($lines -join "`n").Trim()
        }
    } finally {
        $ErrorActionPreference = $prevEap
    }
}

function Test-ContainerRunning {
    param([string]$Name)
    $res = Invoke-Native -Command "docker" -Arguments @("ps", "--filter", "name=$Name", "--filter", "status=running", "--format", "{{.Names}}")
    if ($res.ExitCode -ne 0 -or [string]::IsNullOrWhiteSpace($res.Output)) {
        return $false
    }
    $names = @($res.Output -split "\r?\n" | ForEach-Object { $_.Trim() })
    return ($names -contains $Name)
}

function Resolve-DockerContainer {
    if (Test-ContainerRunning -Name $script:ResolvedContainer) {
        return $true
    }
    if ([string]::IsNullOrWhiteSpace($script:ExplicitContainer)) {
        if (Test-ContainerRunning -Name "songnhat-copilot-production-db-1") {
            $script:ResolvedContainer = "songnhat-copilot-production-db-1"
            return $true
        }
        $res = Invoke-Native -Command "docker" -Arguments @(
            "ps",
            "--filter", "label=com.docker.compose.service=db",
            "--filter", "name=songnhat",
            "--filter", "status=running",
            "--format", "{{.Names}}"
        )
        if ($res.ExitCode -eq 0 -and -not [string]::IsNullOrWhiteSpace($res.Output)) {
            $first = ($res.Output -split "\r?\n")[0].Trim()
            if ($first) {
                $script:ResolvedContainer = $first
                return $true
            }
        }
    }
    return $false
}

# --------------- Detect connection mode & ensure backup directory ---------------
$Stopwatch = [System.Diagnostics.Stopwatch]::StartNew()
$Mode = ""
if (Resolve-DockerContainer) {
    $Mode = "docker"
} elseif ($ResolvedDatabaseUrl -or $ResolvedPgHost) {
    $Mode = "direct"
} else {
    Fail-Script "Khong tim thay container '$ResolvedContainer' va chua cau hinh DATABASE_URL/PGHOST."
}

if (-not (Test-Path -Path $ResolvedBackupDir)) {
    New-Item -ItemType Directory -Path $ResolvedBackupDir -Force | Out-Null
}
$ResolvedBackupDirFull = (Resolve-Path -Path $ResolvedBackupDir).Path

$Timestamp = (Get-Date).ToUniversalTime().ToString("yyyyMMdd_HHmmss")
$BackupFile = Join-Path $ResolvedBackupDirFull "songnhat_copilot_${Timestamp}.dump"
$ChecksumFile = "${BackupFile}.sha256"
$LedgerSnapshotFile = Join-Path $ResolvedBackupDirFull "songnhat_copilot_${Timestamp}.ledger.csv"

Write-Log "=============================================="
Write-Log "SongNhat Copilot -- PostgreSQL Backup (PowerShell)"
Write-Log "DB: $ResolvedDb | Target: $BackupFile"
Write-Log "=============================================="

$ContainerTmpFiles = New-Object System.Collections.Generic.List[string]

try {
    if ($Mode -eq "docker") {
        Write-Log "Che do: docker exec + docker cp -> container '$ResolvedContainer'"

        $ContainerTmpDump = "/tmp/songnhat_backup_${PID}_${Timestamp}.dump"
        $ContainerTmpFiles.Add($ContainerTmpDump)

        $dumpRes = Invoke-Native -Command "docker" -Arguments @(
            "exec", $ResolvedContainer,
            "pg_dump",
            "--username=$ResolvedUser",
            "--dbname=$ResolvedDb",
            "--format=custom",
            "--compress=9",
            "--no-password",
            "--file=$ContainerTmpDump"
        )
        if ($dumpRes.ExitCode -ne 0) {
            Fail-Script "pg_dump trong container '$ResolvedContainer' that bai (exit $($dumpRes.ExitCode)): $($dumpRes.Output)"
        }

        $verifyRes = Invoke-Native -Command "docker" -Arguments @(
            "exec", $ResolvedContainer,
            "pg_restore", "--list", $ContainerTmpDump
        )
        if ($verifyRes.ExitCode -ne 0) {
            Fail-Script "File backup bi hong -- pg_restore --list that bai: $($verifyRes.Output)"
        }

        $cpRes = Invoke-Native -Command "docker" -Arguments @(
            "cp", "${ResolvedContainer}:${ContainerTmpDump}", $BackupFile
        )
        if ($cpRes.ExitCode -ne 0) {
            Fail-Script "docker cp that bai khi lay file dump ra host: $($cpRes.Output)"
        }
    } else {
        Write-Log "Che do: pg_dump truc tiep (PGHOST/DATABASE_URL)"

        if ($ResolvedDatabaseUrl) {
            $dumpRes = Invoke-Native -Command "pg_dump" -Arguments @(
                "--format=custom", "--compress=9", "--file=$BackupFile", $ResolvedDatabaseUrl
            )
        } else {
            $dumpRes = Invoke-Native -Command "pg_dump" -Arguments @(
                "--host=$ResolvedPgHost",
                "--port=$ResolvedPgPort",
                "--username=$ResolvedUser",
                "--dbname=$ResolvedDb",
                "--format=custom",
                "--compress=9",
                "--file=$BackupFile"
            )
        }
        if ($dumpRes.ExitCode -ne 0) {
            Fail-Script "pg_dump truc tiep that bai (exit $($dumpRes.ExitCode)): $($dumpRes.Output)"
        }

        if (Get-Command pg_restore -ErrorAction SilentlyContinue) {
            $verifyRes = Invoke-Native -Command "pg_restore" -Arguments @("--list", $BackupFile)
            if ($verifyRes.ExitCode -ne 0) {
                Fail-Script "File backup bi hong -- pg_restore --list that bai: $($verifyRes.Output)"
            }
        }
    }

    # --------------- Verify backup file ---------------
    if (-not (Test-Path -Path $BackupFile)) {
        Fail-Script "File backup khong ton tai: $BackupFile"
    }
    $BackupSize = (Get-Item -Path $BackupFile).Length
    if ($BackupSize -le 0) {
        Fail-Script "File backup rong (0 bytes): $BackupFile"
    }

    # --------------- Generate SHA256 checksum ---------------
    $HashHex = (Get-FileHash -Path $BackupFile -Algorithm SHA256).Hash.ToLowerInvariant()
    $BackupLeaf = Split-Path -Leaf $BackupFile
    $ChecksumLine = "${HashHex}  ${BackupLeaf}`n"
    Write-Utf8NoBom -Path $ChecksumFile -Content $ChecksumLine

    # --------------- Export deletion_ledgers snapshot (optional) ---------------
    $LedgerSnapshotStatus = "SKIPPED"
    if ($ExportLedgerSnapshot) {
        $HasLedgerSql = "SELECT CASE WHEN to_regclass('public.deletion_ledgers') IS NOT NULL THEN 1 ELSE 0 END;"
        $HasLedger = "0"

        if ($Mode -eq "docker") {
            $chk = Invoke-Native -Command "docker" -Arguments @(
                "exec", $ResolvedContainer, "psql",
                "--username=$ResolvedUser", "--dbname=$ResolvedDb",
                "--no-psqlrc", "--tuples-only", "--no-align",
                "--command=$HasLedgerSql"
            )
            if ($chk.ExitCode -eq 0) { $HasLedger = $chk.Output.Trim() }

            if ($HasLedger -eq "1") {
                $ContainerLedgerCsv = "/tmp/songnhat_ledger_${PID}_${Timestamp}.csv"
                $ContainerTmpFiles.Add($ContainerLedgerCsv)
                $ExportCmd = "\copy (SELECT id, entity_type, entity_id, action, reason, requested_by, requested_at, sla_deadline_at, invalidated_at, status, audit_metadata FROM deletion_ledgers ORDER BY requested_at ASC) TO '${ContainerLedgerCsv}' WITH (FORMAT csv, HEADER true)"
                $exp = Invoke-Native -Command "docker" -Arguments @(
                    "exec", $ResolvedContainer, "psql",
                    "--username=$ResolvedUser", "--dbname=$ResolvedDb",
                    "--no-psqlrc", "--command=$ExportCmd"
                )
                if ($exp.ExitCode -eq 0) {
                    $cpLedger = Invoke-Native -Command "docker" -Arguments @(
                        "cp", "${ResolvedContainer}:${ContainerLedgerCsv}", $LedgerSnapshotFile
                    )
                    if ($cpLedger.ExitCode -ne 0) {
                        Fail-Script "Khong the copy snapshot deletion_ledgers ra host: $($cpLedger.Output)"
                    }
                    $cnt = Invoke-Native -Command "docker" -Arguments @(
                        "exec", $ResolvedContainer, "psql",
                        "--username=$ResolvedUser", "--dbname=$ResolvedDb",
                        "--no-psqlrc", "--tuples-only", "--no-align",
                        "--command=SELECT COUNT(*) FROM deletion_ledgers;"
                    )
                    $LedgerRows = if ($cnt.ExitCode -eq 0) { $cnt.Output.Trim() } else { "0" }
                    $LedgerSnapshotStatus = "$LedgerSnapshotFile ($LedgerRows rows)"
                }
            } else {
                $LedgerSnapshotStatus = "SKIPPED (bang deletion_ledgers chua ton tai)"
            }
        } else {
            $baseArgs = if ($ResolvedDatabaseUrl) {
                @($ResolvedDatabaseUrl, "--no-psqlrc")
            } else {
                @("--host=$ResolvedPgHost", "--port=$ResolvedPgPort", "--username=$ResolvedUser", "--dbname=$ResolvedDb", "--no-psqlrc")
            }
            $chk = Invoke-Native -Command "psql" -Arguments ($baseArgs + @("--tuples-only", "--no-align", "--command=$HasLedgerSql"))
            if ($chk.ExitCode -eq 0) { $HasLedger = $chk.Output.Trim() }

            if ($HasLedger -eq "1") {
                $escapedOut = $LedgerSnapshotFile.Replace("\", "/").Replace("'", "''")
                $ExportCmd = "\copy (SELECT id, entity_type, entity_id, action, reason, requested_by, requested_at, sla_deadline_at, invalidated_at, status, audit_metadata FROM deletion_ledgers ORDER BY requested_at ASC) TO '${escapedOut}' WITH (FORMAT csv, HEADER true)"
                $exp = Invoke-Native -Command "psql" -Arguments ($baseArgs + @("--command=$ExportCmd"))
                if ($exp.ExitCode -eq 0 -and (Test-Path $LedgerSnapshotFile)) {
                    $cnt = Invoke-Native -Command "psql" -Arguments ($baseArgs + @("--tuples-only", "--no-align", "--command=SELECT COUNT(*) FROM deletion_ledgers;"))
                    $LedgerRows = if ($cnt.ExitCode -eq 0) { $cnt.Output.Trim() } else { "0" }
                    $LedgerSnapshotStatus = "$LedgerSnapshotFile ($LedgerRows rows)"
                }
            } else {
                $LedgerSnapshotStatus = "SKIPPED (bang deletion_ledgers chua ton tai)"
            }
        }
    }

    $Stopwatch.Stop()
    $Elapsed = [int][Math]::Floor($Stopwatch.Elapsed.TotalSeconds)

    Write-Log "[OK] Backup hoan tat!"
    Write-Log "   File     : $BackupFile"
    Write-Log "   Size     : $BackupSize bytes"
    Write-Log "   SHA256   : $($ChecksumLine.Trim())"
    Write-Log "   Ledger   : $LedgerSnapshotStatus"
    Write-Log "   Thoi gian: ${Elapsed}s"

    # --------------- Cleanup old backups ---------------
    Write-Log "Don dep backup cu hon $ResolvedRetentionDays ngay..."
    $CutoffUtc = (Get-Date).ToUniversalTime().AddDays(-$ResolvedRetentionDays)
    $OldFiles = Get-ChildItem -Path $ResolvedBackupDirFull -File | Where-Object {
        ($_.Name -match '\.(dump|sql\.gz|sha256|ledger\.csv|ledger\.json)$') -and
        ($_.LastWriteTimeUtc -lt $CutoffUtc)
    }
    foreach ($f in $OldFiles) {
        Write-Log "   Xoa backup cu: $($f.FullName)"
        Remove-Item -Path $f.FullName -Force
    }

    Write-Log "=============================================="
    Write-Log "Backup hoan tat. RPO target < 24h [PASS]"
    Write-Log "=============================================="
} finally {
    if ($Mode -eq "docker" -and $ContainerTmpFiles.Count -gt 0) {
        $rmArgs = @("exec", $ResolvedContainer, "rm", "-f") + $ContainerTmpFiles.ToArray()
        $null = Invoke-Native -Command "docker" -Arguments $rmArgs
    }
}
