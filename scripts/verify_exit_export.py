#!/usr/bin/env python3
"""Neutral OPS-08 verifier/importer; Python stdlib only, no backend imports."""
from __future__ import annotations
import argparse
import hashlib
import json
import sqlite3
import sys
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any

REQUIRED = {
    "cases": "cases.json",
    "knowledge_references": "knowledge_references.json",
    "mappings": "mappings.json",
    "versions": "versions.json",
    "audit_logs": "audit_logs.json",
}

class VerificationError(Exception):
    pass

def load_payload(source: Path) -> tuple[dict[str, Any], dict[str, bytes]]:
    if source.suffix.lower() == ".zip":
        try:
            with zipfile.ZipFile(source) as zf:
                bad = zf.testzip()
                if bad:
                    raise VerificationError(f"ZIP CRC failure: {bad}")
                files: dict[str, bytes] = {}
                for info in zf.infolist():
                    name = PurePosixPath(info.filename)
                    if name.is_absolute() or ".." in name.parts or len(name.parts) != 1:
                        raise VerificationError(f"Unsafe/non-flat ZIP entry: {info.filename}")
                    if not info.is_dir():
                        files[info.filename] = zf.read(info)
        except zipfile.BadZipFile as exc:
            raise VerificationError(f"Invalid ZIP: {exc}") from exc
        missing = [name for name in REQUIRED.values() if name not in files]
        if missing:
            raise VerificationError(f"Missing required datasets: {', '.join(missing)}")
        manifest = json.loads(files.get("manifest.json", b"{}").decode("utf-8"))
        datasets = {key: json.loads(files[filename].decode("utf-8"))
                    for key, filename in REQUIRED.items()}
        if manifest.get("standard") != "SongNhat-OPS-08":
            raise VerificationError("manifest.standard is not SongNhat-OPS-08")
        listed = set(manifest.get("files", []))
        if not set(REQUIRED.values()).issubset(listed):
            raise VerificationError("manifest.files does not list all five datasets")
        for key in ("cases", "knowledge_references", "mappings", "audit_logs"):
            expected = manifest.get("counts", {}).get(key)
            if expected is not None and expected != len(datasets[key]):
                raise VerificationError(f"manifest count mismatch for {key}: {expected} != {len(datasets[key])}")
        return datasets, files
    if source.suffix.lower() == ".json":
        obj = json.loads(source.read_text(encoding="utf-8"))
        if obj.get("standard") != "SongNhat-OPS-08":
            raise VerificationError("JSON standard is not SongNhat-OPS-08")
        datasets = {key: obj.get(key) for key in REQUIRED}
        return datasets, {source.name: source.read_bytes()}
    raise VerificationError("Input must be an OPS-08 .zip or .json file")

def require_list(data: dict[str, Any], key: str) -> list[dict[str, Any]]:
    value = data.get(key)
    if not isinstance(value, list) or any(not isinstance(x, dict) for x in value):
        raise VerificationError(f"{key} must be an array of JSON objects")
    return value

def nonempty_id(row: dict[str, Any], field: str, dataset: str) -> str:
    value = row.get(field)
    if value is None or str(value).strip() == "":
        raise VerificationError(f"{dataset}: missing {field}")
    return str(value)

def verify(data: dict[str, Any]) -> dict[str, Any]:
    cases = require_list(data, "cases")
    knowledge = require_list(data, "knowledge_references")
    mappings = require_list(data, "mappings")
    audits = require_list(data, "audit_logs")
    versions = data.get("versions")
    if not isinstance(versions, dict) or versions.get("export_schema_version") != "1.0.0":
        raise VerificationError("versions must be an object with export_schema_version=1.0.0")
    if versions.get("rfp_standard") != "SongNhat-OPS-08":
        raise VerificationError("versions.rfp_standard is not SongNhat-OPS-08")

    case_ids = [nonempty_id(x, "id", "cases") for x in cases]
    knowledge_ids = [nonempty_id(x, "id", "knowledge_references") for x in knowledge]
    package_ids = [nonempty_id(x, "package_id", "mappings") for x in mappings]
    audit_ids = [("audit_logs:" + nonempty_id(x, "id", "audit_logs")) if x.get("source") == "audit_logs"
                 else ("copilot_packages:" + nonempty_id(x, "package_id", "audit_logs")) for x in audits]
    for label, values in (("case", case_ids), ("knowledge reference", knowledge_ids),
                          ("mapping package", package_ids), ("audit source key", audit_ids)):
        if len(values) != len(set(values)):
            raise VerificationError(f"Duplicate {label} IDs")
    case_set, knowledge_set = set(case_ids), set(knowledge_ids)
    broken_ticket, broken_passage, citation_mismatch = [], [], []
    for mapping in mappings:
        pid = str(mapping["package_id"])
        tid = str(mapping.get("ticket_id") or "")
        if tid not in case_set:
            broken_ticket.append({"package_id": pid, "ticket_id": tid})
        actual = sorted({str(c["passage_id"]) for c in mapping.get("citations", [])
                         if isinstance(c, dict) and c.get("passage_id") is not None})
        declared = sorted({str(x) for x in mapping.get("citation_passage_ids", [])})
        if actual != declared:
            citation_mismatch.append(pid)
        for passage_id in actual:
            if passage_id not in knowledge_set:
                broken_passage.append({"package_id": pid, "passage_id": passage_id})
    if broken_ticket or broken_passage or citation_mismatch:
        raise VerificationError(json.dumps({"broken_ticket_links": broken_ticket,
            "broken_passage_links": broken_passage, "citation_id_mismatch": citation_mismatch}, ensure_ascii=False))

    source_rows = versions.get("knowledge_sources", [])
    if not isinstance(source_rows, list):
        raise VerificationError("versions.knowledge_sources must be an array")
    actual_sources = {(str(x.get("document_code") or ""), str(x.get("document_name") or ""),
                       str(x.get("revision") or ""), str(x.get("status") or "")) for x in knowledge}
    declared_sources = {(str(x.get("document_code") or ""), str(x.get("document_name") or ""),
                         str(x.get("revision") or ""), str(x.get("status") or "")) for x in source_rows}
    missing_sources = actual_sources - declared_sources
    if missing_sources:
        raise VerificationError(f"versions.knowledge_sources omits knowledge references: {sorted(missing_sources)}")

    return {"cases": len(cases), "knowledge_references": len(knowledge),
            "mappings": len(mappings), "versions": 1, "audit_logs": len(audits),
            "case_ids_unique": True, "knowledge_ids_unique": True,
            "package_ids_unique": True, "ticket_links_valid": True,
            "citation_passage_links_valid": True, "citation_id_lists_match": True,
            "knowledge_versions_covered": True,
            "limitations": ["product_id/category_id point to reference tables not included in OPS-08's five datasets",
                            "audit_logs.resource_id is polymorphic and is not asserted as a foreign key"]}

def import_sqlite(data: dict[str, Any], target: Path) -> None:
    if target.exists():
        target.unlink()
    con = sqlite3.connect(target)
    try:
        con.executescript("""
        PRAGMA foreign_keys=ON;
        CREATE TABLE cases (id TEXT PRIMARY KEY, payload TEXT NOT NULL);
        CREATE TABLE knowledge_references (id TEXT PRIMARY KEY, payload TEXT NOT NULL);
        CREATE TABLE mappings (package_id TEXT PRIMARY KEY, ticket_id TEXT NOT NULL REFERENCES cases(id), payload TEXT NOT NULL);
        CREATE TABLE versions (id INTEGER PRIMARY KEY CHECK(id=1), payload TEXT NOT NULL);
        CREATE TABLE audit_logs (record_key TEXT PRIMARY KEY, payload TEXT NOT NULL);
        """)
        for row in data["cases"]:
            con.execute("INSERT INTO cases VALUES (?,?)", (str(row["id"]), json.dumps(row, ensure_ascii=False)))
        for row in data["knowledge_references"]:
            con.execute("INSERT INTO knowledge_references VALUES (?,?)", (str(row["id"]), json.dumps(row, ensure_ascii=False)))
        for row in data["mappings"]:
            con.execute("INSERT INTO mappings VALUES (?,?,?)", (str(row["package_id"]), str(row["ticket_id"]), json.dumps(row, ensure_ascii=False)))
        con.execute("INSERT INTO versions VALUES (1,?)", (json.dumps(data["versions"], ensure_ascii=False),))
        for i, row in enumerate(data["audit_logs"]):
            key = str(row.get("id") or f"copilot_package:{row.get('package_id')}:{i}")
            con.execute("INSERT INTO audit_logs VALUES (?,?)", (key, json.dumps(row, ensure_ascii=False)))
        con.commit()
        fk_errors = con.execute("PRAGMA foreign_key_check").fetchall()
        if fk_errors:
            raise VerificationError(f"SQLite foreign_key_check failed: {fk_errors}")
    finally:
        con.close()

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("source", type=Path, help="songnhat-exit-export.zip or JSON export")
    ap.add_argument("--sqlite", type=Path, default=Path("exit-export-neutral.sqlite3"), help="neutral SQLite import target")
    ap.add_argument("--report", type=Path, default=Path("exit-export-verification.json"), help="verification report path")
    args = ap.parse_args()
    try:
        data, raw = load_payload(args.source)
        report = verify(data)
        import_sqlite(data, args.sqlite)
        report.update({"result": "PASS", "source_file": args.source.name,
                       "source_sha256": hashlib.sha256(args.source.read_bytes()).hexdigest(),
                       "neutral_database": str(args.sqlite),
                       "neutral_database_size_bytes": args.sqlite.stat().st_size,
                       "source_members": sorted(raw)})
        args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0
    except (OSError, json.JSONDecodeError, VerificationError, sqlite3.Error, KeyError, TypeError) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 2

if __name__ == "__main__":
    raise SystemExit(main())
