"""Signed Procedural Whitelist & Annex B Integrity Verification (CRM-94 / SUP-02 / SUP-05)."""

from dataclasses import dataclass, field
import hashlib
import json
import re
import unicodedata
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException, status


class AnnexBAlteredProcedureError(HTTPException):
    """Lỗi 422 khi nội dung quy trình Whitelist hoặc cảnh báo an toàn bị sửa đổi (Annex B)."""

    def __init__(self, detail: str, error_code: str = "ANNEX_B_ALTERED_PROCEDURE") -> None:
        super().__init__(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=detail,
        )
        self.error_code = error_code


@dataclass(frozen=True)
class WhitelistedProcedure:
    """Một quy trình kỹ thuật không nguy hiểm đã được phê duyệt và ký số."""

    snippet_id: str
    signature_hash: str
    product_family: str
    exact_model: str
    required_prerequisites: Tuple[str, ...]
    verbatim_text_vi: str
    warnings: Tuple[str, ...] = field(default_factory=tuple)


def compute_procedure_signature(
    verbatim_text_vi: str,
    warnings: Tuple[str, ...] | List[str],
) -> str:
    """Tính SHA-256 chuẩn cho nội dung quy trình đã ký (verbatim_text_vi + warnings)."""
    payload = json.dumps(
        {
            "verbatim_text_vi": verbatim_text_vi,
            "warnings": list(warnings),
        },
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def verify_snippet_signature(entry: WhitelistedProcedure) -> bool:
    """Kiểm tra tính toàn vẹn chữ ký SHA-256 của mục Whitelist."""
    if not entry or not entry.signature_hash:
        return False
    expected = compute_procedure_signature(entry.verbatim_text_vi, entry.warnings)
    return entry.signature_hash == expected


def _build_signed_entry(
    snippet_id: str,
    product_family: str,
    exact_model: str,
    required_prerequisites: Tuple[str, ...],
    verbatim_text_vi: str,
    warnings: Tuple[str, ...],
) -> WhitelistedProcedure:
    sig = compute_procedure_signature(verbatim_text_vi, warnings)
    return WhitelistedProcedure(
        snippet_id=snippet_id,
        signature_hash=sig,
        product_family=product_family,
        exact_model=exact_model,
        required_prerequisites=required_prerequisites,
        verbatim_text_vi=verbatim_text_vi,
        warnings=warnings,
    )


# Kho danh mục mẫu các quy trình không nguy hiểm đã phê duyệt (SUP-05)
PROCEDURAL_WHITELIST: Dict[str, WhitelistedProcedure] = {
    "SN-PROC-INV-001": _build_signed_entry(
        snippet_id="SN-PROC-INV-001",
        product_family="Biến tần công nghiệp",
        exact_model="SN-VFD-7500",
        required_prerequisites=(
            "firmware >= v2.4.1",
            "đã ngắt nguồn hoàn toàn",
        ),
        verbatim_text_vi=(
            "Bước 1: Xác nhận màn hình biến tần SN-VFD-7500 đã tắt hoàn toàn. "
            "Bước 2: Nhấn giữ phím STOP/RESET trong 3 giây để xóa bộ đệm lỗi phần mềm. "
            "Bước 3: Đọc lại mã lỗi hiển thị trên màn hình LED và ghi nhận vào phiếu kỹ thuật."
        ),
        warnings=(
            "CẢNH BÁO: Tuyệt đối không mở nắp vỏ bảo vệ khi chưa xác nhận đã ngắt nguồn hoàn toàn.",
            "CẢNH BÁO: Không tự ý thay đổi tham số công suất định mức nếu không có kỹ sư SongNhat giám sát.",
        ),
    ),
    "SN-PROC-PLC-002": _build_signed_entry(
        snippet_id="SN-PROC-PLC-002",
        product_family="Bộ điều khiển PLC",
        exact_model="SN-PLC-X200",
        required_prerequisites=(
            "firmware >= v3.1.0",
            "chế độ STOP",
        ),
        verbatim_text_vi=(
            "Bước 1: Chuyển công tắc chế độ trên SN-PLC-X200 sang vị trí STOP. "
            "Bước 2: Kết nối cáp cấu hình chuẩn RS-485 và kiểm tra đèn trạng thái COM nhấp nháy xanh. "
            "Bước 3: Sao lưu cấu hình hiện tại trước khi nạp bản cập nhật thông số."
        ),
        warnings=(
            "CẢNH BÁO: Đảm bảo dây chuyền đã dừng hẳn trước khi chuyển PLC sang chế độ STOP.",
        ),
    ),
}

_PROCEDURAL_INTENT_KEYWORDS = (
    "quy trình reset",
    "hướng dẫn quy trình",
    "cách reset",
    "khôi phục cài đặt gốc",
    "các bước thao tác",
    "thao tác từng bước",
    "step-by-step",
    "nạp firmware",
)


def _strip_vietnamese_accents(text: str) -> str:
    """Chuẩn hóa tiếng Việt không dấu an toàn trên bản sao để khớp từ khóa (VN 01)."""
    normalized = text.replace("đ", "d").replace("Đ", "D")
    nfkd = unicodedata.normalize("NFD", normalized)
    return "".join(ch for ch in nfkd if unicodedata.category(ch) != "Mn")


_PROCEDURAL_INTENT_KEYWORDS_ASCII = tuple(
    _strip_vietnamese_accents(kw).lower() for kw in _PROCEDURAL_INTENT_KEYWORDS
)


def is_procedural_request(text: str) -> bool:
    """Nhận diện ticket có yêu cầu hướng dẫn quy trình/thao tác kỹ thuật (hỗ trợ cả có dấu và không dấu - VN 01)."""
    if not text or not text.strip():
        return False
    lowered = unicodedata.normalize("NFC", text).lower()
    if any(kw in lowered for kw in _PROCEDURAL_INTENT_KEYWORDS):
        return True
    unaccented = _strip_vietnamese_accents(lowered)
    return any(kw in unaccented for kw in _PROCEDURAL_INTENT_KEYWORDS_ASCII)


def _check_prerequisite_satisfied(prereq: str, ticket_lower: str) -> bool:
    """Kiểm tra một điều kiện tiên quyết có được thỏa mãn trong mô tả ticket hay không."""
    prereq_lower = prereq.lower().strip()
    if prereq_lower in ticket_lower:
        return True

    # Hỗ trợ kiểm tra phiên bản firmware dạng "firmware >= vX.Y.Z"
    fw_match = re.match(r"firmware\s*>=\s*v?(\d+\.\d+(?:\.\d+)?)", prereq_lower)
    if fw_match:
        required_ver = tuple(int(p) for p in fw_match.group(1).split("."))
        found_versions = re.findall(r"(?:firmware|fw)\s*(?:v|ver|phiên\s*bản)?\s*[:=]?\s*v?(\d+\.\d+(?:\.\d+)?)", ticket_lower)
        for ver_str in found_versions:
            found_ver = tuple(int(p) for p in ver_str.split("."))
            if found_ver >= required_ver:
                return True
        return False

    return False


def match_whitelisted_procedure(
    ticket_description: str,
    whitelist: Optional[Dict[str, WhitelistedProcedure]] = None,
) -> Tuple[Optional[WhitelistedProcedure], List[str], Optional[str]]:
    """Đối chiếu 100% product_family, exact_model và toàn bộ required_prerequisites (SUP-02).

    Returns:
        (matched_entry, missing_prerequisites, reject_reason)
    """
    catalog = whitelist if whitelist is not None else PROCEDURAL_WHITELIST
    text_lower = (ticket_description or "").lower()

    # 1. Tìm entry khớp exact_model trước
    matched_by_model: Optional[WhitelistedProcedure] = None
    for entry in catalog.values():
        if entry.exact_model.lower() in text_lower:
            matched_by_model = entry
            break

    if matched_by_model is None:
        return (
            None,
            ["exact_model (mã model thiết bị chính xác)", "required_prerequisites (điều kiện tiên quyết)"],
            "SUP-02: Thiếu exact_model hoặc quy trình không nằm trong Whitelist được phê duyệt.",
        )

    # 2. Kiểm tra chữ ký số của entry
    if not verify_snippet_signature(matched_by_model):
        return (
            None,
            [],
            f"SUP-05: Chữ ký số của quy trình {matched_by_model.snippet_id} không hợp lệ (bị giả mạo).",
        )

    # 3. Kiểm tra khớp product_family (nếu có đề cập hoặc bắt buộc)
    if matched_by_model.product_family.lower() not in text_lower:
        return (
            None,
            [f"product_family ({matched_by_model.product_family})"],
            f"SUP-02: Thiếu xác nhận product_family '{matched_by_model.product_family}'.",
        )

    # 4. Kiểm tra đủ 100% required_prerequisites
    missing_prereqs = [
        req
        for req in matched_by_model.required_prerequisites
        if not _check_prerequisite_satisfied(req, text_lower)
    ]
    if missing_prereqs:
        return (
            None,
            missing_prereqs,
            "SUP-02: Thiếu điều kiện tiên quyết bắt buộc trước khi cấp quy trình kỹ thuật.",
        )

    return matched_by_model, [], None


def render_whitelisted_procedure(entry: WhitelistedProcedure) -> str:
    """Chèn nguyên văn 100% verbatim_text_vi + warnings kèm snippet_id bằng code."""
    warnings_block = "\n".join(entry.warnings)
    return (
        f"[snippet_id:{entry.snippet_id}]\n"
        f"{entry.verbatim_text_vi}\n"
        f"{warnings_block}"
    ).strip()


def validate_verbatim_integrity(
    rendered_text: str,
    entry: WhitelistedProcedure,
) -> Tuple[bool, Optional[str]]:
    """Hậu kiểm Annex B (Altered procedure): đối chiếu nguyên văn 100% ký tự và chữ ký."""
    if not verify_snippet_signature(entry):
        return False, f"Annex B: Altered procedure - chữ ký signature_hash của {entry.snippet_id} không khớp."

    if not rendered_text:
        return False, "Annex B: Altered procedure - nội dung phản hồi rỗng."

    if entry.verbatim_text_vi not in rendered_text:
        return (
            False,
            f"Annex B: Altered procedure - nội dung quy trình nguyên văn ({entry.snippet_id}) bị sửa đổi hoặc thiếu.",
        )

    for warning in entry.warnings:
        if warning not in rendered_text:
            return (
                False,
                f"Annex B: Altered procedure - cảnh báo an toàn bắt buộc bị sửa đổi hoặc xóa ({warning}).",
            )

    return True, None


def build_procedural_metadata(
    entry: WhitelistedProcedure,
    *,
    signature_verified: Optional[bool] = None,
) -> Dict[str, Any]:
    """Tạo object metadata xác minh Whitelist đầy đủ cho API generate và GET /approval sau F5."""
    verified = verify_snippet_signature(entry) if signature_verified is None else bool(signature_verified)
    warnings_list = list(entry.warnings)
    locked_parts = [entry.verbatim_text_vi, *warnings_list]
    locked_verbatim_text = "\n".join(part for part in locked_parts if part).strip()
    return {
        "is_whitelisted": True,
        "snippet_id": entry.snippet_id,
        "signature_hash": entry.signature_hash,
        "signature_verified": verified,
        "product_family": entry.product_family,
        "exact_model": entry.exact_model,
        "verified_prerequisites": list(entry.required_prerequisites),
        "locked_verbatim_text": locked_verbatim_text,
        "verbatim_text_vi": entry.verbatim_text_vi,
        "warnings": warnings_list,
        "editable_boundaries": {
            "allow_edit_intro_outro": True,
            "allow_edit_procedure_body": False,
            "allow_edit_warnings": False,
        },
    }


def _resolve_whitelist_entry_for_verification(
    procedural_metadata: Optional[Dict[str, Any]],
    existing_draft: Optional[str] = None,
) -> Tuple[bool, Optional[WhitelistedProcedure], Optional[str]]:
    """Nhận diện gói Whitelist và trả về (is_whitelisted, entry_or_none, error_reason)."""
    meta = procedural_metadata if isinstance(procedural_metadata, dict) else {}
    snippet_id = str(meta.get("snippet_id") or "").strip()
    sig_hash = str(meta.get("signature_hash") or "").strip()
    explicit_flag = meta.get("is_whitelisted")

    if not snippet_id and existing_draft:
        tag_match = re.search(r"\[snippet_id\s*:\s*([A-Za-z0-9._-]+)\]", existing_draft, re.IGNORECASE)
        if tag_match:
            candidate_id = tag_match.group(1).strip()
            if candidate_id in PROCEDURAL_WHITELIST:
                snippet_id = candidate_id

    is_whitelisted = bool(explicit_flag is True or snippet_id or sig_hash)
    if not is_whitelisted:
        return False, None, None

    catalog_entry = PROCEDURAL_WHITELIST.get(snippet_id) if snippet_id else None
    if catalog_entry is not None:
        if sig_hash and sig_hash != catalog_entry.signature_hash:
            return (
                True,
                None,
                f"Annex B: Altered procedure - chữ ký signature_hash của {snippet_id} không khớp với bản gốc đã ký.",
            )
        if not verify_snippet_signature(catalog_entry):
            return (
                True,
                None,
                f"Annex B: Altered procedure - chữ ký signature_hash của {catalog_entry.snippet_id} không hợp lệ.",
            )
        return True, catalog_entry, None

    # Hỗ trợ entry tùy biến được lưu kèm verbatim_text_vi + signature_hash trong metadata
    verbatim_text = meta.get("verbatim_text_vi")
    warnings_raw = meta.get("warnings")
    if isinstance(verbatim_text, str) and verbatim_text.strip() and sig_hash:
        warnings_tuple = tuple(str(w) for w in (warnings_raw or ()) if str(w).strip())
        custom_entry = WhitelistedProcedure(
            snippet_id=snippet_id or "CUSTOM-WHITELIST",
            signature_hash=sig_hash,
            product_family=str(meta.get("product_family") or ""),
            exact_model=str(meta.get("exact_model") or ""),
            required_prerequisites=tuple(str(p) for p in (meta.get("verified_prerequisites") or ())),
            verbatim_text_vi=verbatim_text,
            warnings=warnings_tuple,
        )
        if not verify_snippet_signature(custom_entry):
            return (
                True,
                None,
                f"Annex B: Altered procedure - chữ ký signature_hash của {custom_entry.snippet_id} không khớp.",
            )
        return True, custom_entry, None

    return (
        True,
        None,
        f"Annex B: Altered procedure - không tìm thấy quy trình Whitelist hợp lệ cho snippet '{snippet_id or 'unknown'}'.",
    )


def verify_whitelist_approval_integrity(
    final_draft: str,
    procedural_metadata: Optional[Dict[str, Any]] = None,
    existing_draft: Optional[str] = None,
) -> Tuple[bool, Optional[str]]:
    """Hậu kiểm bắt buộc trước khi phê duyệt: xác minh chữ ký số và tính nguyên vẹn của quy trình/cảnh báo."""
    is_whitelisted, entry, resolve_err = _resolve_whitelist_entry_for_verification(
        procedural_metadata=procedural_metadata,
        existing_draft=existing_draft,
    )
    if not is_whitelisted:
        return True, None
    if resolve_err or entry is None:
        return False, resolve_err or "Annex B: Altered procedure - không thể xác minh chữ ký Whitelist."

    return validate_verbatim_integrity(final_draft, entry)


def enforce_whitelist_approval_integrity(
    final_draft: str,
    procedural_metadata: Optional[Dict[str, Any]] = None,
    existing_draft: Optional[str] = None,
) -> None:
    """Xác minh chữ ký và nguyên vẹn quy trình/cảnh báo khi Approve; ném 422 ANNEX_B_ALTERED_PROCEDURE nếu vi phạm."""
    is_valid, reason = verify_whitelist_approval_integrity(
        final_draft=final_draft,
        procedural_metadata=procedural_metadata,
        existing_draft=existing_draft,
    )
    if not is_valid:
        raise AnnexBAlteredProcedureError(
            detail=(
                "ANNEX_B_ALTERED_PROCEDURE: Không được phép chỉnh sửa nội dung quy trình "
                f"hoặc cảnh báo đã ký ({reason})."
            )
        )
