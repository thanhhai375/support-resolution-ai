"""CRM-80: Unit tests cho Backup/Restore (.sh & .ps1) và Deletion Ledger Replay.

Kiểm tra:
1. Cấu trúc, cú pháp và line-ending của cả 4 script (.sh, .ps1) và replay_deletion_ledger.sql.
2. .gitignore & backups/.gitignore loại trừ đầy đủ *.dump, *.sha256, *.ledger.csv, *.ledger.json.
3. Logic replay_deletion_ledger.sql bao phủ đủ 4 entity_type và 3 action, đúng ràng buộc DB.
4. Thực thi kiểm thử chức năng (mocked docker/psql/pg_dump/pg_restore) cho cả .sh và .ps1:
   - backup tạo .dump, .sha256, .ledger.csv, verify pg_restore --list, dọn file > 7 ngày.
   - restore kiểm tra SHA256 (chặn nếu sai), xuất deletion_ledgers trước pg_restore,
     phát lại deletion_ledgers sau pg_restore (kể cả khi DB gốc mất trắng + --ledger-file JSON/CSV),
     đo RTO và chạy healthcheck.
"""
from __future__ import annotations

import os
import shutil
import stat
import subprocess
import time
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPTS_DIR = REPO_ROOT / "scripts"

BACKUP_SH = SCRIPTS_DIR / "backup_db.sh"
RESTORE_SH = SCRIPTS_DIR / "restore_db.sh"
BACKUP_PS1 = SCRIPTS_DIR / "backup_db.ps1"
RESTORE_PS1 = SCRIPTS_DIR / "restore_db.ps1"
REPLAY_SQL = SCRIPTS_DIR / "replay_deletion_ledger.sql"


def _run_utf8(
    args: list[str],
    *,
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
    timeout: int = 30,
) -> subprocess.CompletedProcess[str]:
    """Chạy subprocess và luôn giải mã stdout/stderr bằng UTF-8 (tránh cp1252 trên Windows)."""
    return subprocess.run(
        args,
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )


def _find_working_bash() -> str | None:
    """Tìm bash thực sự chạy được (tránh WSL stub trên Windows)."""
    candidates = [
        r"C:\Program Files\Git\bin\bash.exe",
        r"C:\Program Files (x86)\Git\bin\bash.exe",
        shutil.which("bash"),
    ]
    for cand in candidates:
        if not cand or not Path(cand).exists():
            continue
        try:
            proc = _run_utf8([cand, "-c", "echo bash_ok"], timeout=10)
            if proc.returncode == 0 and "bash_ok" in (proc.stdout or ""):
                return cand
        except OSError:
            continue
    return None


def _prepend_bin_to_path(env: dict[str, str], bin_dir: Path) -> None:
    """Chèn bin_dir lên đầu PATH đúng chuẩn cả Windows (Path/PATH) lẫn Linux (case-sensitive PATH)."""
    existing_path = env.get("PATH") or env.get("Path") or ""
    env.pop("Path", None)
    env["PATH"] = f"{bin_dir}{os.pathsep}{existing_path}" if existing_path else str(bin_dir)


def _find_powershell() -> str | None:
    """Tìm powershell.exe hoặc pwsh trên hệ thống."""
    for name in ("powershell", "pwsh"):
        found = shutil.which(name)
        if found:
            return found
    return None


# ===========================================================================
# 1. Static & structural tests for all 4 scripts + replay SQL + gitignore
# ===========================================================================


class TestCRM80ScriptStructure:
    """Kiểm tra tồn tại, line ending, cú pháp và các cờ bắt buộc của 4 script + SQL."""

    @pytest.mark.parametrize("path", [BACKUP_SH, RESTORE_SH, BACKUP_PS1, RESTORE_PS1, REPLAY_SQL])
    def test_all_script_files_exist(self, path: Path):
        assert path.exists(), f"Thiếu file: {path}"

    @pytest.mark.parametrize("path", [BACKUP_SH, RESTORE_SH, REPLAY_SQL])
    def test_shell_and_sql_have_lf_only(self, path: Path):
        assert b"\r\n" not in path.read_bytes(), f"{path.name} phải dùng LF, không dùng CRLF"

    def test_bash_syntax_valid(self):
        bash = _find_working_bash()
        if not bash:
            pytest.skip("Không tìm thấy bash khả dụng")
        for sh_file in (BACKUP_SH, RESTORE_SH):
            res = _run_utf8([bash, "-n", sh_file.as_posix()], timeout=15)
            assert res.returncode == 0, f"Lỗi cú pháp bash trong {sh_file.name}: {res.stderr}"

    def test_powershell_syntax_valid(self):
        ps = _find_powershell()
        if not ps:
            pytest.skip("PowerShell không có sẵn trên môi trường này")
        for ps_file in (BACKUP_PS1, RESTORE_PS1):
            cmd = (
                "try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8; "
                "$OutputEncoding = [System.Text.Encoding]::UTF8 } catch {}; "
                "$errors = $null; $tokens = $null; "
                f"$null = [System.Management.Automation.Language.Parser]::ParseFile('{ps_file}', [ref]$tokens, [ref]$errors); "
                "if ($errors.Count -gt 0) { $errors | ForEach-Object { Write-Error $_.Message }; exit 1 }"
            )
            res = _run_utf8([ps, "-NoProfile", "-Command", cmd], timeout=15)
            assert res.returncode == 0, f"Lỗi cú pháp PowerShell trong {ps_file.name}: {res.stderr}"

    def test_backup_ps1_uses_binary_safe_docker_cp_and_sha256(self):
        text = BACKUP_PS1.read_text(encoding="utf-8")
        assert "docker" in text and "cp" in text, "backup_db.ps1 phải dùng docker cp để không hỏng binary .dump"
        assert "pg_dump" in text and "--format=custom" in text
        assert "pg_restore" in text and "--list" in text
        assert "Get-FileHash" in text and "SHA256" in text
        assert "RetentionDays" in text
        assert "deletion_ledgers" in text

    def test_restore_ps1_has_required_features(self):
        text = RESTORE_PS1.read_text(encoding="utf-8")
        for needle in (
            "[switch]$Latest",
            "[switch]$Yes",
            "$LedgerFile",
            "Get-FileHash",
            "SHA256",
            "pg_restore",
            "--list",
            "deletion_ledgers",
            "replay_deletion_ledger.sql",
            "pg_isready",
            "14400",
            "UTF8Encoding($false)",
        ):
            assert needle in text, f"restore_db.ps1 thiếu '{needle}'"

    def test_restore_sh_has_deletion_ledger_replay_and_fallback(self):
        text = RESTORE_SH.read_text(encoding="utf-8")
        for needle in (
            "--latest",
            "--yes",
            "--ledger-file",
            "pg_restore --list",
            "deletion_ledgers",
            "replay_deletion_ledger.sql",
            "pg_isready",
            "14400",
        ):
            assert needle in text, f"restore_db.sh thiếu '{needle}'"

    def test_backup_sh_supports_ledger_snapshot_and_retention(self):
        text = BACKUP_SH.read_text(encoding="utf-8")
        for needle in (
            "pg_dump",
            "--format=custom",
            "pg_restore --list",
            "RETENTION_DAYS",
            "EXPORT_LEDGER_SNAPSHOT",
            "deletion_ledgers",
            "ledger.csv",
        ):
            assert needle in text, f"backup_db.sh thiếu '{needle}'"

    def test_replay_sql_covers_all_entities_actions_and_constraints(self):
        sql = REPLAY_SQL.read_text(encoding="utf-8")
        for entity in ("DOCUMENT", "KNOWLEDGE_PASSAGE", "CUSTOMER_DATA", "TICKET"):
            assert entity in sql, f"replay_deletion_ledger.sql thiếu entity_type '{entity}'"
        for action in ("WITHDRAW", "DELETE_REQUEST", "TOMBSTONE"):
            assert action in sql, f"replay_deletion_ledger.sql thiếu action '{action}'"
        # Đảm bảo tuân thủ chk_knowledge_approval: is_approved = FALSE đi kèm approved_at = NULL
        assert "is_approved = FALSE" in sql
        assert "approved_at = NULL" in sql
        assert "ON CONFLICT (id) DO UPDATE" in sql
        assert "to_regclass('public.knowledge_passages')" in sql
        assert "SYNCED=" in sql and "REPLAYED=" in sql

    def test_gitignore_excludes_ledger_snapshots(self):
        root_gi = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8")
        backups_gi = (REPO_ROOT / "backups" / ".gitignore").read_text(encoding="utf-8")
        assert "backups/*.ledger.csv" in root_gi
        assert "*.ledger.csv" in backups_gi


# ===========================================================================
# 2. Functional mocked CLI tests for .sh scripts
# ===========================================================================


def _create_mock_cli_for_bash(bin_dir: Path, state_dir: Path, *, db_has_ledger: bool = True) -> None:
    """Tạo mock docker + sha256sum trong bin_dir để chạy thử backup_db.sh / restore_db.sh."""
    docker_script = bin_dir / "docker"
    has_ledger_val = "1" if db_has_ledger else "0"
    docker_script.write_text(
        rf"""#!/usr/bin/env bash
set -e
STATE_DIR="{state_dir.as_posix()}"
cmd="$1"
shift || true

if [ "$cmd" = "ps" ]; then
    echo "songnhat-db"
    exit 0
fi

if [ "$cmd" = "exec" ]; then
    while [ $# -gt 0 ]; do
        case "$1" in
            -i|-t|-it) shift ;;
            *) break ;;
        esac
    done
    container="$1"
    shift || true
    sub="$1"
    shift || true

    if [ "$sub" = "pg_dump" ]; then
        echo "MOCK_PGDMP_CUSTOM_BINARY"
        exit 0
    elif [ "$sub" = "pg_restore" ]; then
        if printf '%s\n' "$@" | grep -qx -- "--list"; then
            cat > /dev/null
            echo "1; 1234 5678 TABLE public deletion_ledgers songnhat"
            exit 0
        fi
        cat > /dev/null
        echo "pg_restore" >> "$STATE_DIR/calls.log"
        exit 0
    elif [ "$sub" = "pg_isready" ]; then
        exit 0
    elif [ "$sub" = "rm" ]; then
        exit 0
    elif [ "$sub" = "sh" ]; then
        # sh -c "cat > '/tmp/...'"
        cat > "$STATE_DIR/copied_csv.csv"
        exit 0
    elif [ "$sub" = "psql" ]; then
        args="$*"
        if echo "$args" | grep -q "to_regclass('public.deletion_ledgers')"; then
            echo "{has_ledger_val}"
            exit 0
        elif echo "$args" | grep -q "information_schema.tables"; then
            echo "tables=14 | users=4 | knowledge_passages=6 | tickets=5 | deletion_ledgers=1"
            exit 0
        elif echo "$args" | grep -q "SELECT COUNT(\*) FROM deletion_ledgers"; then
            if [ "{has_ledger_val}" = "1" ]; then echo "1"; else echo "0"; fi
            exit 0
        elif echo "$args" | grep -q "TO STDOUT WITH (FORMAT csv"; then
            printf 'id,entity_type,entity_id,action,reason,requested_by,requested_at,sla_deadline_at,invalidated_at,status,audit_metadata\n'
            printf '11111111-1111-4111-8111-111111111111,KNOWLEDGE_PASSAGE,passage-001,WITHDRAW,Thu hoi test,admin@songnhat.vn,2026-12-05T10:00:00Z,2026-12-05T10:05:00Z,2026-12-05T10:00:01Z,COMPLETED,{{}}\n'
            exit 0
        elif echo "$args" | grep -q "pg_terminate_backend"; then
            exit 0
        else
            # Replay session stdin
            cat > "$STATE_DIR/replay_session.sql"
            echo "SYNCED=1 | REPLAYED=1 | AFFECTED_TARGETS=1 (knowledge=1, tickets=0, customer_links=0, case_events=0)"
            exit 0
        fi
    fi
fi
exit 0
""",
        encoding="utf-8",
        newline="\n",
    )
    docker_script.chmod(docker_script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


class TestBashBackupRestoreBehavior:
    """Chạy kiểm thử chức năng thực tế đối với backup_db.sh và restore_db.sh (mock docker)."""

    def test_backup_and_restore_sh_with_ledger_replay(self, tmp_path: Path):
        bash = _find_working_bash()
        if not bash:
            pytest.skip("Không tìm thấy bash khả dụng")

        bin_dir = tmp_path / "bin"
        bin_dir.mkdir()
        state_dir = tmp_path / "state"
        state_dir.mkdir()
        backup_dir = tmp_path / "backups"
        backup_dir.mkdir()

        # Tạo file cũ > 8 ngày để kiểm tra dọn backup quá hạn (kể cả .ledger.csv)
        old_dump = backup_dir / "old_20200101_000000.dump"
        old_ledger = backup_dir / "old_20200101_000000.ledger.csv"
        old_dump.write_bytes(b"old")
        old_ledger.write_text("id\n", encoding="utf-8")
        old_ts = time.time() - (9 * 86400)
        os.utime(old_dump, (old_ts, old_ts))
        os.utime(old_ledger, (old_ts, old_ts))

        _create_mock_cli_for_bash(bin_dir, state_dir, db_has_ledger=True)

        env = os.environ.copy()
        _prepend_bin_to_path(env, bin_dir)
        env["BACKUP_DIR"] = backup_dir.as_posix()
        env["RETENTION_DAYS"] = "7"

        # 1. Chạy backup_db.sh
        b_res = _run_utf8([bash, BACKUP_SH.as_posix()], cwd=REPO_ROOT, env=env, timeout=30)
        assert b_res.returncode == 0, f"backup_db.sh lỗi:\n{b_res.stdout}\n{b_res.stderr}"
        dumps = list(backup_dir.glob("songnhat_copilot_*.dump"))
        assert len(dumps) == 1
        assert (backup_dir / f"{dumps[0].name}.sha256").exists()
        assert (backup_dir / f"{dumps[0].stem}.ledger.csv").exists()
        assert not old_dump.exists(), "File .dump > 7 ngày phải bị xóa"
        assert not old_ledger.exists(), "File .ledger.csv > 7 ngày phải bị xóa"

        # 2. Chạy restore_db.sh --latest --yes
        r_res = _run_utf8(
            [bash, RESTORE_SH.as_posix(), "--latest", "--yes"],
            cwd=REPO_ROOT,
            env=env,
            timeout=30,
        )
        assert r_res.returncode == 0, f"restore_db.sh lỗi:\n{r_res.stdout}\n{r_res.stderr}"
        assert "SYNCED=1 | REPLAYED=1" in r_res.stdout
        assert "pg_restore" in (state_dir / "calls.log").read_text(encoding="utf-8")
        replay_sql_sent = (state_dir / "replay_session.sql").read_text(encoding="utf-8")
        assert "_replay_deletion_ledgers" in replay_sql_sent
        assert "ON CONFLICT (id) DO UPDATE" in replay_sql_sent

        # 3. Kiểm tra checksum sai phải chặn restore
        sha_file = backup_dir / f"{dumps[0].name}.sha256"
        sha_file.write_text("0" * 64 + f"  {dumps[0].name}\n", encoding="utf-8")
        bad_res = _run_utf8(
            [bash, RESTORE_SH.as_posix(), "--latest", "--yes"],
            cwd=REPO_ROOT,
            env=env,
            timeout=30,
        )
        assert bad_res.returncode != 0
        assert "Checksum" in (bad_res.stdout + bad_res.stderr)

    def test_restore_sh_with_external_json_ledger_when_db_wiped(self, tmp_path: Path):
        bash = _find_working_bash()
        if not bash:
            pytest.skip("Không tìm thấy bash khả dụng")

        bin_dir = tmp_path / "bin"
        bin_dir.mkdir()
        state_dir = tmp_path / "state"
        state_dir.mkdir()
        backup_dir = tmp_path / "backups"
        backup_dir.mkdir()

        _create_mock_cli_for_bash(bin_dir, state_dir, db_has_ledger=False)
        dump_file = backup_dir / "songnhat_copilot_20261205_000000.dump"
        dump_file.write_bytes(b"MOCK_DUMP_DATA")

        ext_json = tmp_path / "external_ledger.json"
        ext_json.write_text(
            '[{"id": "22222222-2222-4222-8222-222222222222", "entity_type": "TICKET", '
            '"entity_id": "TK-999", "action": "DELETE_REQUEST", "reason": "Wiped DB recovery", '
            '"requested_by": "admin@songnhat.vn", "status": "COMPLETED"}]',
            encoding="utf-8",
        )

        env = os.environ.copy()
        _prepend_bin_to_path(env, bin_dir)
        env["BACKUP_DIR"] = backup_dir.as_posix()

        r_res = _run_utf8(
            [bash, RESTORE_SH.as_posix(), dump_file.as_posix(), "--yes", "--ledger-file", ext_json.as_posix()],
            cwd=REPO_ROOT,
            env=env,
            timeout=30,
        )
        assert r_res.returncode == 0, f"restore_db.sh với JSON ledger lỗi:\n{r_res.stdout}\n{r_res.stderr}"
        replay_sql_sent = (state_dir / "replay_session.sql").read_text(encoding="utf-8")
        assert "jsonb_populate_recordset" in replay_sql_sent
        assert "ON CONFLICT (id) DO UPDATE" in replay_sql_sent


# ===========================================================================
# 3. Functional mocked CLI tests for .ps1 scripts (Windows PowerShell)
# ===========================================================================


def _create_mock_docker_for_ps1(bin_dir: Path, state_dir: Path, *, db_has_ledger: bool = True) -> None:
    """Tạo mock docker cho cả Windows (docker.cmd) và Linux/macOS (docker +x) để test .ps1."""
    import sys

    mock_py = bin_dir / "mock_docker.py"
    has_ledger_val = "1" if db_has_ledger else "0"
    mock_py.write_text(
        f"""import pathlib, sys

state_dir = pathlib.Path({repr(str(state_dir))})
container_fs = state_dir / "container_fs"
container_fs.mkdir(parents=True, exist_ok=True)
args = sys.argv[1:]

if not args:
    sys.exit(1)

cmd = args[0]
if cmd == "ps":
    print("songnhat-db")
    sys.exit(0)

if cmd == "cp":
    src, dst = args[1], args[2]
    if ":" in src and not (len(src) >= 2 and src[1] == ":" and src[0].isalpha()):
        cpath = src.split(":", 1)[1].lstrip("/")
        data = (container_fs / cpath).read_bytes()
        pathlib.Path(dst).write_bytes(data)
    elif ":" in dst and not (len(dst) >= 2 and dst[1] == ":" and dst[0].isalpha()):
        cpath = dst.split(":", 1)[1].lstrip("/")
        target = container_fs / cpath
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(pathlib.Path(src).read_bytes())
    sys.exit(0)

if cmd == "exec":
    rest = [a for a in args[1:] if a not in ("-i", "-t", "-it")]
    container, sub = rest[0], rest[1]
    sub_args = rest[2:]
    joined = " ".join(sub_args)

    if sub == "pg_dump":
        out_file = [a.split("=", 1)[1] for a in sub_args if a.startswith("--file=")][0]
        target = container_fs / out_file.lstrip("/")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"PGDMP_BINARY_TEST_PAYLOAD\\x00\\xff")
        sys.exit(0)
    elif sub == "pg_restore":
        if "--list" in sub_args:
            print("1; 1234 5678 TABLE public deletion_ledgers songnhat")
            sys.exit(0)
        with (state_dir / "calls.log").open("a", encoding="utf-8") as fh:
            fh.write("pg_restore\\n")
        sys.exit(0)
    elif sub == "pg_isready":
        sys.exit(0)
    elif sub == "rm":
        sys.exit(0)
    elif sub == "psql":
        if "to_regclass('public.deletion_ledgers')" in joined:
            print("{has_ledger_val}")
            sys.exit(0)
        if "information_schema.tables" in joined:
            print("tables=14 | users=4 | knowledge_passages=6 | tickets=5 | deletion_ledgers=1")
            sys.exit(0)
        if "SELECT COUNT(*) FROM deletion_ledgers" in joined:
            print("1" if "{has_ledger_val}" == "1" else "0")
            sys.exit(0)
        if "\\\\copy" in joined and "TO '" in joined:
            out_path = joined.split("TO '", 1)[1].split("'", 1)[0].lstrip("/")
            target = container_fs / out_path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(
                "id,entity_type,entity_id,action,reason,requested_by,requested_at,sla_deadline_at,invalidated_at,status,audit_metadata\\n"
                "33333333-3333-4333-8333-333333333333,KNOWLEDGE_PASSAGE,kp-ps1-01,WITHDRAW,Test PS1,admin@songnhat.vn,2026-12-05T10:00:00Z,2026-12-05T10:05:00Z,2026-12-05T10:00:01Z,COMPLETED,{{}}\\n",
                encoding="utf-8",
            )
            sys.exit(0)
        if "pg_terminate_backend" in joined:
            sys.exit(0)
        if "-f" in sub_args:
            fpath = sub_args[sub_args.index("-f") + 1].lstrip("/")
            content = (container_fs / fpath).read_text(encoding="utf-8")
            (state_dir / "replay_session.sql").write_text(content, encoding="utf-8")
            print("SYNCED=1 | REPLAYED=1 | AFFECTED_TARGETS=1 (knowledge=1, tickets=0, customer_links=0, case_events=0)")
            sys.exit(0)
sys.exit(0)
""",
        encoding="utf-8",
    )
    docker_cmd = bin_dir / "docker.cmd"
    docker_cmd.write_text(f'@echo off\r\n"{sys.executable}" "{mock_py}" %*\r\n', encoding="utf-8")

    docker_sh = bin_dir / "docker"
    docker_sh.write_text(
        f'#!/usr/bin/env sh\nexec "{Path(sys.executable).as_posix()}" "{mock_py.as_posix()}" "$@"\n',
        encoding="utf-8",
        newline="\n",
    )
    docker_sh.chmod(0o755)


class TestPowerShellBackupRestoreBehavior:
    """Chạy kiểm thử chức năng thực tế đối với backup_db.ps1 và restore_db.ps1 (mock docker)."""

    def test_backup_and_restore_ps1_with_ledger_replay_and_json_fallback(self, tmp_path: Path):
        ps = _find_powershell()
        if not ps:
            pytest.skip("PowerShell không có sẵn trên môi trường này")

        bin_dir = tmp_path / "bin"
        bin_dir.mkdir()
        state_dir = tmp_path / "state"
        state_dir.mkdir()
        backup_dir = tmp_path / "backups"
        backup_dir.mkdir()

        old_dump = backup_dir / "old_20200101_000000.dump"
        old_ledger = backup_dir / "old_20200101_000000.ledger.csv"
        old_dump.write_bytes(b"old")
        old_ledger.write_text("id\n", encoding="utf-8")
        old_ts = time.time() - (9 * 86400)
        os.utime(old_dump, (old_ts, old_ts))
        os.utime(old_ledger, (old_ts, old_ts))

        _create_mock_docker_for_ps1(bin_dir, state_dir, db_has_ledger=True)
        assert (bin_dir / "docker.cmd").exists()
        docker_unix = bin_dir / "docker"
        assert docker_unix.exists()
        assert b"\r\n" not in docker_unix.read_bytes()
        bash = _find_working_bash()
        if bash:
            sh_chk = _run_utf8([bash, docker_unix.as_posix(), "ps"], timeout=10)
            assert sh_chk.returncode == 0 and "songnhat-db" in sh_chk.stdout

        env = os.environ.copy()
        _prepend_bin_to_path(env, bin_dir)
        env["PYTHONUTF8"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"

        # 1. Chạy backup_db.ps1
        b_res = _run_utf8(
            [
                ps, "-NoProfile", "-ExecutionPolicy", "Bypass",
                "-File", str(BACKUP_PS1),
                "-BackupDir", str(backup_dir),
                "-RetentionDays", "7",
            ],
            cwd=REPO_ROOT,
            env=env,
            timeout=30,
        )
        assert b_res.returncode == 0, f"backup_db.ps1 lỗi:\n{b_res.stdout}\n{b_res.stderr}"
        dumps = list(backup_dir.glob("songnhat_copilot_*.dump"))
        assert len(dumps) == 1
        # Binary integrity preserved (including \x00\xff bytes)
        assert dumps[0].read_bytes() == b"PGDMP_BINARY_TEST_PAYLOAD\x00\xff"
        sha_file = backup_dir / f"{dumps[0].name}.sha256"
        assert sha_file.exists()
        assert not sha_file.read_bytes().startswith(b"\xef\xbb\xbf"), ".sha256 không được chứa UTF-8 BOM"
        assert (backup_dir / f"{dumps[0].stem}.ledger.csv").exists()
        assert not old_dump.exists()
        assert not old_ledger.exists()

        # 2. Chạy restore_db.ps1 -Latest -Yes kèm -LedgerFile JSON
        ext_json = tmp_path / "ext_ledger.json"
        ext_json.write_text(
            '[{"id": "44444444-4444-4444-8444-444444444444", "entity_type": "CUSTOMER_DATA", '
            '"entity_id": "cust-001", "action": "DELETE_REQUEST", "reason": "GDPR deletion", '
            '"requested_by": "manager@songnhat.vn", "status": "PENDING"}]',
            encoding="utf-8",
        )
        r_res = _run_utf8(
            [
                ps, "-NoProfile", "-ExecutionPolicy", "Bypass",
                "-File", str(RESTORE_PS1),
                "-Latest", "-Yes",
                "-BackupDir", str(backup_dir),
                "-LedgerFile", str(ext_json),
            ],
            cwd=REPO_ROOT,
            env=env,
            timeout=30,
        )
        assert r_res.returncode == 0, f"restore_db.ps1 lỗi:\n{r_res.stdout}\n{r_res.stderr}"
        assert "SYNCED=1 | REPLAYED=1" in r_res.stdout
        replay_sql_sent = (state_dir / "replay_session.sql").read_text(encoding="utf-8")
        assert "songnhat_replay_live_" in replay_sql_sent
        assert "songnhat_replay_ext_" in replay_sql_sent
        assert "ON CONFLICT (id) DO UPDATE" in replay_sql_sent

        # 3. Checksum sai phải dừng restore
        sha_file.write_text("f" * 64 + f"  {dumps[0].name}\n", encoding="utf-8")
        bad_res = _run_utf8(
            [
                ps, "-NoProfile", "-ExecutionPolicy", "Bypass",
                "-File", str(RESTORE_PS1),
                "-Latest", "-Yes",
                "-BackupDir", str(backup_dir),
            ],
            cwd=REPO_ROOT,
            env=env,
            timeout=30,
        )
        assert bad_res.returncode != 0
        assert "Checksum" in (bad_res.stdout + bad_res.stderr)
