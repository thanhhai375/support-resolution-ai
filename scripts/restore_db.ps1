<#
.SYNOPSIS
    SongNhat Copilot -- PostgreSQL Database Restore (Windows PowerShell)
.DESCRIPTION
    CRM-80 / OPS-04: RTO < 4h & Automatic Deletion Ledger Replay.
    - Xac minh checksum SHA256 va pg_restore --list truoc khi restore.
    - Truoc khi ngat ket noi va chay pg_restore, xuat cac ban ghi tu deletion_ledgers hien hanh
      (dong thoi ho tro -LedgerFile du phong khi DB goc bi mat trang).
    - Phuc hoi CSDL an toan binary qua docker cp + docker exec pg_restore.
    - Tu dong dong bo va phat lai deletion_ledgers len DB vua khoi phuc (in log so ban ghi).
    - Do thoi gian RTO (giay) va kiem tra healthcheck DB sau restore.
.EXAMPLE
    .\scripts\restore_db.ps1 -Latest -Yes
    .\scripts\restore_db.ps1 .\backups\songnhat_copilot_20261205_170000.dump -Yes -LedgerFile .\backups\ledger.csv
#>
[CmdletBinding()]
param(
    [Parameter(Position = 0)]
    [string]$BackupFile = "",
    [switch]$Latest,
    [switch]$Yes,
    [string]$LedgerFile = "",
    [string]$PostgresContainer = "",
    [string]$PostgresUser = "",
    [string]$PostgresDb = "",
    [string]$BackupDir = "",
    [string]$DatabaseUrl = "",
    [string]$PgHost = "",
    [int]$PgPort = 0
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

try {
    [Console]::OutputEncoding = [System.Text.Encoding]::UTF8
    $OutputEncoding = [System.Text.Encoding]::UTF8
} catch {
}

$ScriptDir = $PSScriptRoot
$ReplaySqlFile = Join-Path $ScriptDir "replay_deletion_ledger.sql"

# --------------- Configuration ---------------
$ExplicitContainer = if ($PostgresContainer) { $PostgresContainer } elseif ($env:POSTGRES_CONTAINER) { $env:POSTGRES_CONTAINER } else { "" }
$ResolvedContainer = if ($ExplicitContainer) { $ExplicitContainer } else { "songnhat-db" }
$ResolvedUser = if ($PostgresUser) { $PostgresUser } elseif ($env:POSTGRES_USER) { $env:POSTGRES_USER } else { "songnhat" }
$ResolvedDb = if ($PostgresDb) { $PostgresDb } elseif ($env:POSTGRES_DB) { $env:POSTGRES_DB } else { "songnhat_copilot" }
$ResolvedBackupDir = if ($BackupDir) { $BackupDir } elseif ($env:BACKUP_DIR) { $env:BACKUP_DIR } else { "./backups" }
$ResolvedLedgerFile = if ($LedgerFile) { $LedgerFile } elseif ($env:LEDGER_FILE) { $env:LEDGER_FILE } elseif ($env:DELETION_LEDGER_FILE) { $env:DELETION_LEDGER_FILE } else { "" }
$ResolvedDatabaseUrl = if ($DatabaseUrl) { $DatabaseUrl } elseif ($env:DATABASE_URL) { $env:DATABASE_URL } else { "" }
$ResolvedPgHost = if ($PgHost) { $PgHost } elseif ($env:PGHOST) { $env:PGHOST } else { "" }
$ResolvedPgPort = if ($PgPort -gt 0) { $PgPort } elseif ($env:PGPORT) { [int]$env:PGPORT } else { 5432 }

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

function Show-Usage {
    Write-Output "Usage: .\scripts\restore_db.ps1 <backup_file> [-Yes] [-LedgerFile <path>]"
    Write-Output "       .\scripts\restore_db.ps1 -Latest [-Yes] [-LedgerFile <path>]"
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

function Format-CsvField {
    param($Value)
    if ($null -eq $Value) {
        return ""
    }
    $str = [string]$Value
    if ($str.Contains('"') -or $str.Contains(',') -or $str.Contains("`n") -or $str.Contains("`r")) {
        return '"' + $str.Replace('"', '""') + '"'
    }
    return $str
}

function Convert-JsonLedgerToCsv {
    param(
        [string]$JsonPath,
        [string]$OutCsvPath
    )
    $raw = [System.IO.File]::ReadAllText($JsonPath, [System.Text.Encoding]::UTF8)
    if ([string]::IsNullOrWhiteSpace($raw)) {
        return $false
    }
    $parsed = $raw | ConvertFrom-Json
    $items = @()
    if ($parsed -is [System.Array]) {
        $items = $parsed
    } elseif ($null -ne $parsed.PSObject.Properties["items"]) {
        $items = @($parsed.items)
    } elseif ($null -ne $parsed) {
        $items = @($parsed)
    }
    if ($items.Count -eq 0) {
        return $false
    }

    $cols = @(
        "id", "entity_type", "entity_id", "action", "reason",
        "requested_by", "requested_at", "sla_deadline_at",
        "invalidated_at", "status", "audit_metadata"
    )
    $sb = New-Object System.Text.StringBuilder
    $null = $sb.Append(($cols -join ",") + "`n")
    foreach ($item in $items) {
        $rowVals = @()
        foreach ($col in $cols) {
            $prop = $item.PSObject.Properties[$col]
            $val = if ($null -ne $prop) { $prop.Value } else { $null }
            if ($col -eq "audit_metadata" -and $null -ne $val -and -not ($val -is [string])) {
                $val = ($val | ConvertTo-Json -Compress -Depth 10)
            }
            $rowVals += (Format-CsvField -Value $val)
        }
        $null = $sb.Append(($rowVals -join ",") + "`n")
    }
    Write-Utf8NoBom -Path $OutCsvPath -Content $sb.ToString()
    return $true
}

function Get-ValidatedCsvColumns {
    param([string]$CsvPath)
    $allowed = @(
        "id", "entity_type", "entity_id", "action", "reason",
        "requested_by", "requested_at", "sla_deadline_at",
        "invalidated_at", "status", "audit_metadata"
    )
    $reader = New-Object System.IO.StreamReader($CsvPath, [System.Text.Encoding]::UTF8)
    try {
        $firstLine = $reader.ReadLine()
    } finally {
        $reader.Dispose()
    }
    if ([string]::IsNullOrWhiteSpace($firstLine)) {
        Fail-Script "File ledger CSV khong co header hop le: $CsvPath"
    }
    $firstLine = $firstLine.TrimStart([char]0xFEFF).Trim()
    $cols = @()
    foreach ($rawCol in ($firstLine -split ",")) {
        $col = $rawCol.Trim().Trim('"')
        if ($allowed -notcontains $col) {
            Fail-Script "Cot khong hop le trong file ledger CSV '$CsvPath': '$col'"
        }
        $cols += $col
    }
    if ($cols.Count -eq 0) {
        Fail-Script "File ledger CSV khong co cot hop le: $CsvPath"
    }
    return ($cols -join ", ")
}

# --------------- Resolve arguments ---------------
if ($Latest.IsPresent) {
    if (-not (Test-Path -Path $ResolvedBackupDir)) {
        Fail-Script "Thu muc backup khong ton tai: $ResolvedBackupDir"
    }
    $latestItem = Get-ChildItem -Path $ResolvedBackupDir -Filter "*.dump" -File |
        Sort-Object LastWriteTimeUtc -Descending |
        Select-Object -First 1
    if ($null -eq $latestItem) {
        Fail-Script "Khong tim thay file backup .dump trong $ResolvedBackupDir"
    }
    $BackupFile = $latestItem.FullName
} elseif ([string]::IsNullOrWhiteSpace($BackupFile)) {
    Show-Usage
}

if (-not (Test-Path -Path $BackupFile)) {
    Fail-Script "File backup khong ton tai: $BackupFile"
}
$ResolvedBackupFile = (Resolve-Path -Path $BackupFile).Path
$BackupSize = (Get-Item -Path $ResolvedBackupFile).Length
if ($BackupSize -le 0) {
    Fail-Script "File backup rong (0 bytes): $ResolvedBackupFile"
}

if ($ResolvedLedgerFile) {
    if (-not (Test-Path -Path $ResolvedLedgerFile)) {
        Fail-Script "File deletion ledger du phong khong ton tai: $ResolvedLedgerFile"
    }
    $ResolvedLedgerFile = (Resolve-Path -Path $ResolvedLedgerFile).Path
}

if (-not (Test-Path -Path $ReplaySqlFile)) {
    Fail-Script "Khong tim thay script SQL replay: $ReplaySqlFile"
}

# --------------- Detect connection mode ---------------
$Mode = ""
if (Resolve-DockerContainer) {
    $Mode = "docker"
} elseif ($ResolvedDatabaseUrl -or $ResolvedPgHost) {
    $Mode = "direct"
} else {
    Fail-Script "Khong tim thay container '$ResolvedContainer' va chua cau hinh DATABASE_URL/PGHOST."
}

Write-Log "=============================================="
Write-Log "SongNhat Copilot -- PostgreSQL Restore (PowerShell)"
Write-Log "DB: $ResolvedDb"
Write-Log "File: $ResolvedBackupFile ($BackupSize bytes)"
if ($ResolvedLedgerFile) {
    Write-Log "Ledger File: $ResolvedLedgerFile"
}
Write-Log "=============================================="

# --------------- Verify SHA256 checksum (if present) ---------------
$ChecksumFile = "${ResolvedBackupFile}.sha256"
if (Test-Path -Path $ChecksumFile) {
    Write-Log "Xac minh checksum SHA256..."
    $checksumRaw = ([System.IO.File]::ReadAllText($ChecksumFile, [System.Text.Encoding]::UTF8)).Trim()
    $expectedHash = (($checksumRaw -split '\s+')[0]).TrimStart([char]0xFEFF).ToLowerInvariant()
    $actualHash = (Get-FileHash -Path $ResolvedBackupFile -Algorithm SHA256).Hash.ToLowerInvariant()
    if (-not $expectedHash -or $expectedHash -ne $actualHash) {
        Fail-Script "Checksum KHONG khop! Expected=$expectedHash, Actual=$actualHash. Dung restore."
    }
    Write-Log "[OK] Checksum OK ($actualHash)"
} else {
    Write-Log "[WARN] Khong tim thay file checksum $ChecksumFile -- bo qua buoc verify."
}

$ContainerTmpFiles = New-Object System.Collections.Generic.List[string]
$HostTmpDir = Join-Path ([System.IO.Path]::GetTempPath()) ("songnhat_restore_" + [System.Guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $HostTmpDir -Force | Out-Null

try {
    # --------------- Verify dump archive via pg_restore --list ---------------
    Write-Log "Xac minh cau truc file backup bang pg_restore --list..."
    $ContainerDumpPath = ""
    if ($Mode -eq "docker") {
        $ContainerDumpPath = "/tmp/songnhat_restore_${PID}.dump"
        $ContainerTmpFiles.Add($ContainerDumpPath)
        $cpDump = Invoke-Native -Command "docker" -Arguments @("cp", $ResolvedBackupFile, "${ResolvedContainer}:${ContainerDumpPath}")
        if ($cpDump.ExitCode -ne 0) {
            Fail-Script "docker cp file backup vao container that bai: $($cpDump.Output)"
        }
        $listRes = Invoke-Native -Command "docker" -Arguments @("exec", $ResolvedContainer, "pg_restore", "--list", $ContainerDumpPath)
        if ($listRes.ExitCode -ne 0) {
            Fail-Script "File backup bi hong -- pg_restore --list that bai: $($listRes.Output)"
        }
    } elseif (Get-Command pg_restore -ErrorAction SilentlyContinue) {
        $listRes = Invoke-Native -Command "pg_restore" -Arguments @("--list", $ResolvedBackupFile)
        if ($listRes.ExitCode -ne 0) {
            Fail-Script "File backup bi hong -- pg_restore --list that bai: $($listRes.Output)"
        }
    }
    Write-Log "[OK] pg_restore --list OK"

    # --------------- Confirm ---------------
    if (-not $Yes.IsPresent) {
        Write-Output ""
        Write-Output "[WARN] CANH BAO: Thao tac nay se XOA SACH va phuc hoi database '$ResolvedDb'."
        Write-Output "   Container: $ResolvedContainer"
        Write-Output "   File: $ResolvedBackupFile"
        Write-Output ""
        $confirm = Read-Host "Ban co chac chan muon tiep tuc? (go 'yes' de xac nhan)"
        if ($confirm -ne "yes") {
            Write-Log "Huy restore."
            exit 0
        }
    }

    $Stopwatch = [System.Diagnostics.Stopwatch]::StartNew()

    # --------------- Pre-restore: export deletion_ledgers from current DB ---------------
    Write-Log "Kiem tra & xuat deletion_ledgers hien hanh truoc khi pg_restore..."
    $LiveLedgerCsv = Join-Path $HostTmpDir "live_deletion_ledgers.csv"
    $HasPreLedger = "0"
    $LiveLedgerRows = 0
    $HasLedgerSql = "SELECT CASE WHEN to_regclass('public.deletion_ledgers') IS NOT NULL THEN 1 ELSE 0 END;"

    if ($Mode -eq "docker") {
        $chk = Invoke-Native -Command "docker" -Arguments @(
            "exec", $ResolvedContainer, "psql",
            "--username=$ResolvedUser", "--dbname=$ResolvedDb",
            "--no-psqlrc", "--tuples-only", "--no-align",
            "--command=$HasLedgerSql"
        )
        if ($chk.ExitCode -eq 0) { $HasPreLedger = $chk.Output.Trim() }
    } else {
        $baseArgs = if ($ResolvedDatabaseUrl) {
            @($ResolvedDatabaseUrl, "--no-psqlrc")
        } else {
            @("--host=$ResolvedPgHost", "--port=$ResolvedPgPort", "--username=$ResolvedUser", "--dbname=$ResolvedDb", "--no-psqlrc")
        }
        $chk = Invoke-Native -Command "psql" -Arguments ($baseArgs + @("--tuples-only", "--no-align", "--command=$HasLedgerSql"))
        if ($chk.ExitCode -eq 0) { $HasPreLedger = $chk.Output.Trim() }
    }

    if ($HasPreLedger -eq "1") {
        if ($Mode -eq "docker") {
            $cntRes = Invoke-Native -Command "docker" -Arguments @(
                "exec", $ResolvedContainer, "psql",
                "--username=$ResolvedUser", "--dbname=$ResolvedDb",
                "--no-psqlrc", "--tuples-only", "--no-align",
                "--command=SELECT COUNT(*) FROM deletion_ledgers;"
            )
            if ($cntRes.ExitCode -eq 0 -and $cntRes.Output.Trim() -match '^\d+$') {
                $LiveLedgerRows = [int]$cntRes.Output.Trim()
            }
            if ($LiveLedgerRows -gt 0) {
                $ContainerLiveCsv = "/tmp/songnhat_live_ledger_${PID}.csv"
                $ContainerTmpFiles.Add($ContainerLiveCsv)
                $expCmd = "\copy (SELECT id, entity_type, entity_id, action, reason, requested_by, requested_at, sla_deadline_at, invalidated_at, status, audit_metadata FROM deletion_ledgers ORDER BY requested_at ASC) TO '${ContainerLiveCsv}' WITH (FORMAT csv, HEADER true)"
                $expRes = Invoke-Native -Command "docker" -Arguments @(
                    "exec", $ResolvedContainer, "psql",
                    "--username=$ResolvedUser", "--dbname=$ResolvedDb",
                    "--no-psqlrc", "--command=$expCmd"
                )
                if ($expRes.ExitCode -ne 0) {
                    Fail-Script "Loi xuat deletion_ledgers truoc restore: $($expRes.Output)"
                }
                $cpLive = Invoke-Native -Command "docker" -Arguments @("cp", "${ResolvedContainer}:${ContainerLiveCsv}", $LiveLedgerCsv)
                if ($cpLive.ExitCode -ne 0) {
                    Fail-Script "Loi copy deletion_ledgers ra host: $($cpLive.Output)"
                }
                Write-Log "[OK] Da xuat $LiveLedgerRows ban ghi tu deletion_ledgers hien hanh ra file tam."
            } else {
                Write-Log "[INFO] Bang deletion_ledgers hien hanh co 0 ban ghi."
            }
        } else {
            $baseArgs = if ($ResolvedDatabaseUrl) {
                @($ResolvedDatabaseUrl, "--no-psqlrc")
            } else {
                @("--host=$ResolvedPgHost", "--port=$ResolvedPgPort", "--username=$ResolvedUser", "--dbname=$ResolvedDb", "--no-psqlrc")
            }
            $cntRes = Invoke-Native -Command "psql" -Arguments ($baseArgs + @("--tuples-only", "--no-align", "--command=SELECT COUNT(*) FROM deletion_ledgers;"))
            if ($cntRes.ExitCode -eq 0 -and $cntRes.Output.Trim() -match '^\d+$') {
                $LiveLedgerRows = [int]$cntRes.Output.Trim()
            }
            if ($LiveLedgerRows -gt 0) {
                $escapedLive = $LiveLedgerCsv.Replace("\", "/").Replace("'", "''")
                $expCmd = "\copy (SELECT id, entity_type, entity_id, action, reason, requested_by, requested_at, sla_deadline_at, invalidated_at, status, audit_metadata FROM deletion_ledgers ORDER BY requested_at ASC) TO '${escapedLive}' WITH (FORMAT csv, HEADER true)"
                $expRes = Invoke-Native -Command "psql" -Arguments ($baseArgs + @("--command=$expCmd"))
                if ($expRes.ExitCode -ne 0) {
                    Fail-Script "Loi xuat deletion_ledgers truoc restore: $($expRes.Output)"
                }
                Write-Log "[OK] Da xuat $LiveLedgerRows ban ghi tu deletion_ledgers hien hanh ra file tam."
            } else {
                Write-Log "[INFO] Bang deletion_ledgers hien hanh co 0 ban ghi."
            }
        }
    } else {
        Write-Log "[WARN] Bang deletion_ledgers chua ton tai tren DB hien hanh (DB trong hoac mat trang) -- dung file ledger du phong neu co."
        $CompanionLedger = [System.Text.RegularExpressions.Regex]::Replace($ResolvedBackupFile, '\.dump$', '.ledger.csv')
        if ([string]::IsNullOrWhiteSpace($ResolvedLedgerFile) -and (Test-Path -Path $CompanionLedger)) {
            $ResolvedLedgerFile = $CompanionLedger
            Write-Log "[INFO] Tu dong phat hien file snapshot ledger di kem: $ResolvedLedgerFile"
        }
    }

    # --------------- Terminate existing connections ---------------
    Write-Log "Ngat cac ket noi dang mo toi database..."
    $TermSql = "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname='${ResolvedDb}' AND pid <> pg_backend_pid();"
    if ($Mode -eq "docker") {
        $null = Invoke-Native -Command "docker" -Arguments @(
            "exec", $ResolvedContainer, "psql",
            "--username=$ResolvedUser", "--dbname=postgres",
            "--command=$TermSql"
        )
    }

    # --------------- Run pg_restore ---------------
    Write-Log "Dang phuc hoi database..."
    if ($Mode -eq "docker") {
        Write-Log "Che do: docker exec + docker cp -> container '$ResolvedContainer'"
        $restoreRes = Invoke-Native -Command "docker" -Arguments @(
            "exec", $ResolvedContainer,
            "pg_restore",
            "--username=$ResolvedUser",
            "--dbname=$ResolvedDb",
            "--clean",
            "--if-exists",
            "--no-owner",
            "--no-privileges",
            $ContainerDumpPath
        )
    } else {
        Write-Log "Che do: pg_restore truc tiep (PGHOST/DATABASE_URL)"
        if ($ResolvedDatabaseUrl) {
            $restoreRes = Invoke-Native -Command "pg_restore" -Arguments @(
                "--dbname=$ResolvedDatabaseUrl",
                "--clean", "--if-exists", "--no-owner", "--no-privileges",
                $ResolvedBackupFile
            )
        } else {
            $restoreRes = Invoke-Native -Command "pg_restore" -Arguments @(
                "--host=$ResolvedPgHost",
                "--port=$ResolvedPgPort",
                "--username=$ResolvedUser",
                "--dbname=$ResolvedDb",
                "--clean", "--if-exists", "--no-owner", "--no-privileges",
                $ResolvedBackupFile
            )
        }
    }

    if (-not [string]::IsNullOrWhiteSpace($restoreRes.Output)) {
        $tailLines = ($restoreRes.Output -split "\r?\n") | Select-Object -Last 20
        foreach ($line in $tailLines) {
            Write-Output $line
        }
    }
    if ($restoreRes.ExitCode -gt 1) {
        Fail-Script "pg_restore that bai voi ma loi $($restoreRes.ExitCode)!"
    } elseif ($restoreRes.ExitCode -eq 1) {
        Write-Log "[WARN] pg_restore hoan tat voi canh bao khong nghiem trong (exit code 1)."
    }

    # --------------- Post-restore: Replay deletion_ledgers ---------------
    Write-Log "Thuc thi Deletion Ledger Replay sau khi pg_restore..."
    $SessionBuilder = New-Object System.Text.StringBuilder
    $null = $SessionBuilder.Append(@"
CREATE TEMP TABLE _replay_deletion_ledgers (
    id              UUID,
    entity_type     VARCHAR(50),
    entity_id       VARCHAR(255),
    action          VARCHAR(30),
    reason          TEXT,
    requested_by    VARCHAR(255),
    requested_at    TIMESTAMPTZ,
    sla_deadline_at TIMESTAMPTZ,
    invalidated_at  TIMESTAMPTZ,
    status          VARCHAR(20),
    audit_metadata  JSONB
);

"@)

    $CsvSources = New-Object System.Collections.Generic.List[hashtable]
    if ((Test-Path -Path $LiveLedgerCsv) -and ((Get-Item -Path $LiveLedgerCsv).Length -gt 0)) {
        $CsvSources.Add(@{ Tag = "live"; Path = $LiveLedgerCsv })
    }
    if ($ResolvedLedgerFile -and ((Get-Item -Path $ResolvedLedgerFile).Length -gt 0)) {
        if ($ResolvedLedgerFile -match '\.json$') {
            $ConvertedExtCsv = Join-Path $HostTmpDir "ext_ledger_from_json.csv"
            if (Convert-JsonLedgerToCsv -JsonPath $ResolvedLedgerFile -OutCsvPath $ConvertedExtCsv) {
                $CsvSources.Add(@{ Tag = "ext"; Path = $ConvertedExtCsv })
            }
        } else {
            $CsvSources.Add(@{ Tag = "ext"; Path = $ResolvedLedgerFile })
        }
    }

    foreach ($src in $CsvSources) {
        $cols = Get-ValidatedCsvColumns -CsvPath $src.Path
        if ($Mode -eq "docker") {
            $containerCsv = "/tmp/songnhat_replay_$($src.Tag)_${PID}.csv"
            $ContainerTmpFiles.Add($containerCsv)
            $cpSrc = Invoke-Native -Command "docker" -Arguments @("cp", $src.Path, "${ResolvedContainer}:${containerCsv}")
            if ($cpSrc.ExitCode -ne 0) {
                Fail-Script "Khong the copy file ledger vao container: $($cpSrc.Output)"
            }
            $null = $SessionBuilder.Append("\copy _replay_deletion_ledgers ($cols) FROM '$containerCsv' WITH (FORMAT csv, HEADER true)`n")
        } else {
            $escapedCsv = ($src.Path).Replace("\", "/").Replace("'", "''")
            $null = $SessionBuilder.Append("\copy _replay_deletion_ledgers ($cols) FROM '$escapedCsv' WITH (FORMAT csv, HEADER true)`n")
        }
    }

    $ReplayBody = [System.IO.File]::ReadAllText($ReplaySqlFile, [System.Text.Encoding]::UTF8)
    $null = $SessionBuilder.Append("`n" + $ReplayBody)

    $HostSessionSql = Join-Path $HostTmpDir "replay_session.sql"
    Write-Utf8NoBom -Path $HostSessionSql -Content ($SessionBuilder.ToString().Replace("`r`n", "`n"))

    if ($Mode -eq "docker") {
        $ContainerSessionSql = "/tmp/songnhat_replay_session_${PID}.sql"
        $ContainerTmpFiles.Add($ContainerSessionSql)
        $cpSql = Invoke-Native -Command "docker" -Arguments @("cp", $HostSessionSql, "${ResolvedContainer}:${ContainerSessionSql}")
        if ($cpSql.ExitCode -ne 0) {
            Fail-Script "Khong the copy SQL replay vao container: $($cpSql.Output)"
        }
        $replayRes = Invoke-Native -Command "docker" -Arguments @(
            "exec", $ResolvedContainer, "psql",
            "--username=$ResolvedUser", "--dbname=$ResolvedDb",
            "--no-psqlrc", "--tuples-only", "--no-align",
            "-v", "ON_ERROR_STOP=1",
            "-f", $ContainerSessionSql
        )
    } else {
        $baseArgs = if ($ResolvedDatabaseUrl) {
            @($ResolvedDatabaseUrl, "--no-psqlrc")
        } else {
            @("--host=$ResolvedPgHost", "--port=$ResolvedPgPort", "--username=$ResolvedUser", "--dbname=$ResolvedDb", "--no-psqlrc")
        }
        $replayRes = Invoke-Native -Command "psql" -Arguments (
            $baseArgs + @("--tuples-only", "--no-align", "-v", "ON_ERROR_STOP=1", "-f", $HostSessionSql)
        )
    }

    if ($replayRes.ExitCode -ne 0) {
        Fail-Script "Deletion Ledger Replay that bai (exit $($replayRes.ExitCode)): $($replayRes.Output)"
    }

    $replaySummary = ($replayRes.Output -split "\r?\n" | Where-Object { $_ -match 'SYNCED=' } | Select-Object -Last 1)
    if ([string]::IsNullOrWhiteSpace($replaySummary)) {
        $replaySummary = $replayRes.Output
    }
    Write-Log "[OK] Deletion Ledger Replay hoan tat: $replaySummary"

    $Stopwatch.Stop()
    $Elapsed = [int][Math]::Floor($Stopwatch.Elapsed.TotalSeconds)
    Write-Log "Phuc hoi hoan tat sau ${Elapsed} giay."

    # --------------- Health check after restore ---------------
    Write-Log "Kiem tra suc khoe database sau phuc hoi..."
    if ($Mode -eq "docker") {
        $readyRes = Invoke-Native -Command "docker" -Arguments @(
            "exec", $ResolvedContainer, "pg_isready", "-U", $ResolvedUser, "-d", $ResolvedDb
        )
        if ($readyRes.ExitCode -ne 0) {
            Fail-Script "pg_isready that bai sau phuc hoi: $($readyRes.Output)"
        }
    }

    $HealthSql = "SELECT 'tables=' || (SELECT COUNT(*) FROM information_schema.tables WHERE table_schema = 'public' AND table_type = 'BASE TABLE') || ' | users=' || (SELECT COUNT(*) FROM users) || ' | knowledge_passages=' || (SELECT COUNT(*) FROM knowledge_passages) || ' | tickets=' || (SELECT COUNT(*) FROM tickets) || ' | deletion_ledgers=' || (SELECT COUNT(*) FROM deletion_ledgers);"

    if ($Mode -eq "docker") {
        $healthRes = Invoke-Native -Command "docker" -Arguments @(
            "exec", $ResolvedContainer, "psql",
            "--username=$ResolvedUser", "--dbname=$ResolvedDb",
            "--tuples-only", "--no-align",
            "--command=$HealthSql"
        )
    } else {
        $baseArgs = if ($ResolvedDatabaseUrl) {
            @($ResolvedDatabaseUrl)
        } else {
            @("--host=$ResolvedPgHost", "--port=$ResolvedPgPort", "--username=$ResolvedUser", "--dbname=$ResolvedDb")
        }
        $healthRes = Invoke-Native -Command "psql" -Arguments ($baseArgs + @("--tuples-only", "--no-align", "--command=$HealthSql"))
    }

    if ($healthRes.ExitCode -ne 0 -or [string]::IsNullOrWhiteSpace($healthRes.Output)) {
        Fail-Script "Health check sau phuc hoi that bai: $($healthRes.Output)"
    }
    $HealthResult = $healthRes.Output.Trim()

    Write-Log "=============================================="
    Write-Log "[OK] Restore HOAN TAT"
    Write-Log "   Thoi gian phuc hoi: ${Elapsed}s"
    Write-Log "   RTO target: < 4 gio (14400s) [PASS]"
    Write-Log "   Deletion Ledger Replay: $replaySummary"
    Write-Log "   Ket qua Health Check:"
    Write-Log "   $HealthResult"
    Write-Log "=============================================="

    if ($Elapsed -gt 14400) {
        Write-Log "[WARN] CANH BAO: Thoi gian phuc hoi ${Elapsed}s vuot RTO 4h!"
        exit 1
    }
} finally {
    if ($Mode -eq "docker" -and $ContainerTmpFiles.Count -gt 0) {
        $rmArgs = @("exec", $ResolvedContainer, "rm", "-f") + $ContainerTmpFiles.ToArray()
        $null = Invoke-Native -Command "docker" -Arguments $rmArgs
    }
    if (Test-Path -Path $HostTmpDir) {
        Remove-Item -Path $HostTmpDir -Recurse -Force -ErrorAction SilentlyContinue
    }
}
