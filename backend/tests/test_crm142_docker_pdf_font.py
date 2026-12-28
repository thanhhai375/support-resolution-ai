"""CRM-142 viec 3 - KIEM TRA tren may host cac PDF do container Docker tao ra (ABB va SD700).

Dau vao: docs/qa/evidence/crm142_docker_pdf/{abb,sd700}_vietnamese_font.pdf va font_info.json
Tao bang script crm142_docker_make_pdf.py chay trong container (xem huong dan).
Neu chua co PDF thi test SKIP (khong tinh la Pass).
"""
import json
import os
import unicodedata
from pathlib import Path

import pytest
from pypdf import PdfReader

BACKEND_DIR = Path(__file__).resolve().parent.parent
PDF_DIR = Path(os.getenv("CRM142_DOCKER_PDF_DIR") or (BACKEND_DIR.parent / "docs" / "qa" / "evidence" / "crm142_docker_pdf"))

EXPECTED = {
    "abb": ("VNFONT-ABB-2026", ["Kính gửi quý khách", "Biến tần ABB ACS580", "quá dòng", "Đề nghị kiểm tra cáp động cơ",
                                "ngắn mạch", "thời gian tăng tốc", "Kỹ sư Nguyễn Văn Phê Duyệt", "PHẢN HỒI HỖ TRỢ KỸ THUẬT CHÍNH THỨC"]),
    "sd700": ("VNFONT-SD700-2026", ["Kính gửi quý khách", "Biến tần SD700", "quá dòng", "Đề nghị kiểm tra tải cơ khí",
                                    "thông số giới hạn dòng", "Kỹ sư Nguyễn Văn Phê Duyệt", "PHẢN HỒI HỖ TRỢ KỸ THUẬT CHÍNH THỨC"]),
}


def _pdf(key: str) -> Path:
    p = PDF_DIR / f"{key}_vietnamese_font.pdf"
    if not p.exists():
        pytest.skip(f"Chua co {p}. Hay chay script tao PDF trong Docker truoc.")
    return p


def _text(path: Path) -> str:
    return unicodedata.normalize("NFC", "\n".join(pg.extract_text() or "" for pg in PdfReader(str(path)).pages))


def _fonts(path: Path) -> set:
    names = set()
    for page in PdfReader(str(path)).pages:
        for ref in ((page.get("/Resources") or {}).get("/Font") or {}).values():
            names.add(str(ref.get_object().get("/BaseFont", "")))
    return names


@pytest.mark.parametrize("key", ["abb", "sd700"])
def test_docker_pdf_has_full_vietnamese_diacritics(key):
    path = _pdf(key)
    assert path.read_bytes().startswith(b"%PDF-")
    marker, phrases = EXPECTED[key]
    text = _text(path)
    assert marker in text, f"Khong thay ma tham chieu {marker}: {text[:200]!r}"
    missing = [p for p in phrases if p not in text]
    assert not missing, f"{key}: PDF mat/sai dau tieng Viet, thieu: {missing}. Trich duoc: {text[:300]!r}"


@pytest.mark.parametrize("key", ["abb", "sd700"])
def test_docker_pdf_embeds_dejavu_font(key):
    names = _fonts(_pdf(key))
    assert names, "PDF khong khai bao font"
    embedded = [n for n in names if "+" in n]
    assert embedded, f"{key}: khong nhung font Unicode (chi co font du phong): {names}"
    assert any("DejaVu" in n for n in embedded), f"{key}: font nhung khong phai DejaVu: {embedded}"
    # Luu y: reportlab luon khai bao san /Helvetica trong PDF nhung khong dung; chi can font DejaVu da duoc NHUNG.


def test_font_info_from_container_registered_unicode_font():
    p = PDF_DIR / "font_info.json"
    if not p.exists():
        pytest.skip("Chua co font_info.json")
    info = json.loads(p.read_text(encoding="utf-8"))
    assert info["registered_font"] == "SongNhatUnicode", info
    assert info["dejavu_dir_exists"] is True, info
    assert any(f.startswith("DejaVuSans") for f in info["dejavu_files"]), info
