"""CRM-142 viec 3 - CHAY BEN TRONG container backend: tao PDF tieng Viet bang ham xuat PDF THAT cua backend.

Khong can DB. Dung dung ham `_build_customer_pdf` (backend/app/api/v1/camunda_workflow.py).
Ghi: <thu muc ra>/abb_*.pdf, sd700_*.pdf va font_info.json
Cach dung (trong container):  python /qa/crm142_docker_make_pdf.py /out
"""
import json
import os
import sys
from types import SimpleNamespace

sys.path.insert(0, os.environ.get("APP_DIR", "/app"))
out_dir = sys.argv[1] if len(sys.argv) > 1 else "/out"
os.makedirs(out_dir, exist_ok=True)

from app.api.v1 import camunda_workflow as cw  # noqa: E402

font_name, bold_name = cw._register_unicode_pdf_fonts()
dejavu_dir = "/usr/share/fonts/truetype/dejavu"
info = {
    "registered_font": font_name,
    "registered_bold_font": bold_name,
    "dejavu_dir_exists": os.path.isdir(dejavu_dir),
    "dejavu_files": sorted(os.listdir(dejavu_dir))[:10] if os.path.isdir(dejavu_dir) else [],
}

CASES = {
    "abb": dict(
        ticket_number="QA-ABB-0001",
        subject="Biến tần ABB ACS580 báo lỗi quá dòng 2310 khi tăng tốc",
        description="Biến tần ABB ACS580 báo lỗi 2310 quá dòng khi tăng tốc.",
        draft="Kính gửi quý khách,\nBiến tần ABB ACS580 báo lỗi 2310 quá dòng. Đề nghị kiểm tra cáp động cơ, "
              "đoạn ngắn mạch và kéo dài thời gian tăng tốc.\nMã tham chiếu: VNFONT-ABB-2026",
        citation={"document_name": "ABB ACS580 Firmware Manual", "section_name": "Lỗi 2310 OVERCURRENT",
                  "page_number": 313, "document_code": "3AXD50000016097"},
    ),
    "sd700": dict(
        ticket_number="QA-SD700-0001",
        subject="Biến tần SD700 báo lỗi quá dòng E001 khi tăng tốc",
        description="Biến tần SD700 báo lỗi E001 quá dòng khi tăng tốc.",
        draft="Kính gửi quý khách,\nBiến tần SD700 báo lỗi E001 quá dòng. Đề nghị kiểm tra tải cơ khí, "
              "đặt lại thông số giới hạn dòng và thời gian tăng tốc.\nMã tham chiếu: VNFONT-SD700-2026",
        citation={"document_name": "Hướng dẫn sử dụng biến tần SD700", "section_name": "Bảo vệ quá dòng",
                  "page_number": 62, "document_code": "SD700-UM-V3"},
    ),
}

for key, c in CASES.items():
    ticket = SimpleNamespace(id=c["ticket_number"], ticket_number=c["ticket_number"],
                             subject=c["subject"], description=c["description"])
    package = SimpleNamespace(draft_response=c["draft"], draft=c["draft"], citations=[c["citation"]])
    pdf = cw._build_customer_pdf(ticket, package, "Kỹ sư Nguyễn Văn Phê Duyệt")
    path = os.path.join(out_dir, f"{key}_vietnamese_font.pdf")
    with open(path, "wb") as fh:
        fh.write(pdf)
    info[f"{key}_bytes"] = len(pdf)

with open(os.path.join(out_dir, "font_info.json"), "w", encoding="utf-8") as fh:
    json.dump(info, fh, ensure_ascii=False, indent=2)
print(json.dumps(info, ensure_ascii=False, indent=2))
