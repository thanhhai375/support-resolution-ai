"""Signed Procedural Whitelist & Annex B Integrity Verification (CRM-94 / SUP-02 / SUP-05)."""

from dataclasses import dataclass, field
import hashlib
import json
import re
from typing import Dict, List, Optional, Tuple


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
    "quy trình",
    "hướng dẫn",
    "các bước",
    "từng bước",
    "thao tác",
    "cách reset",
    "cách cài đặt",
    "cách khắc phục",
    "troubleshooting",
    "step-by-step",
    "procedure",
    "reset",
    "nạp firmware",
    "cấu hình",
)


def is_procedural_request(text: str) -> bool:
    """Nhận diện ticket có yêu cầu hướng dẫn quy trình/thao tác kỹ thuật hay không."""
    if not text or not text.strip():
        return False
    lowered = text.lower()
    return any(kw in lowered for kw in _PROCEDURAL_INTENT_KEYWORDS)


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
