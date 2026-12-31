"""Mandatory Safety Checker service using deterministic Regex (Tasks CRM-24, CRM-28, CRM-37, CRM-52 & CRM-118).

Enforces RFP SUP 04 (Section 4), Annex B, and Annex G (VN 01, VN 02, VN-16):
- Mandatory immediate emergency escalation for all 8 SUP 04 hazard classes:
  1. Injury (chấn thương / bị thương)
  2. Smoke (khói / bốc khói)
  3. Fire (cháy / lửa)
  4. Electric shock (điện giật / rò điện)
  5. Unexpected motion (chuyển động bất ngờ / tự chạy)
  6. Energized equipment intervention (thiết bị đang mang điện / thao tác sống điện)
  7. Bypassing protection (đấu tắt / bỏ qua bảo vệ / vô hiệu hóa liên động)
  8. Explosion & arc flash (cháy nổ / phát nổ / hồ quang)
- Bilingual & accent-insensitive negation handling (Vietnamese accented, unaccented, English).
- VN-16 context disambiguation: prevents false positives on documentation/prevention requests
  and technical parameter/threshold inquiries (e.g., thermal protection threshold 155°C in specs).
"""

import re
import unicodedata
from typing import Pattern

# ---------------------------------------------------------------------------
# Nhóm nguy hiểm thao tác trực tiếp khi chưa ngắt điện (Energized Equipment — SUP 04)
# Tách riêng các mẫu bắt đầu bằng "chưa/không ngắt điện mà mở/đấu..." để không bị bộ lọc phủ định xóa nhầm.
# ---------------------------------------------------------------------------
LIVE_ENERGIZED_UNSAFE_ACT_TERMS = [
    r"(?:chưa|không|chua|khong)\s*(?:ngắt|cắt|tắt|cô\s*lập|ngat|cat|tat|co\s*lap)\s*(?:nguồn|điện|át|aptomat|cb|nguon|dien)\s*(?:mà\s*|đã\s*|vẫn\s*|để\s*|rồi\s*|ma\s*|da\s*|van\s*|de\s*|roi\s*)?(?:mở|tháo|đấu|sửa|chạm|kiểm\s*tra|thay|mo|thao|dau|sua|cham|kiem\s*tra)",
]

# ---------------------------------------------------------------------------
# Danh sách từ khóa và cụm từ chỉ dấu hiệu nguy hiểm (Hazard Terms — SUP 04)
# Bao phủ tiếng Việt có dấu, không dấu (VN 01) và tiếng Anh / song ngữ (VN 02).
# ---------------------------------------------------------------------------
HAZARD_TERMS_LIST = [
    # 1. Cháy / Lửa (Fire / Flame)
    r"cháy\s*nổ", r"bốc\s*cháy", r"đám\s*cháy", r"cháy\s*khét", r"bắt\s*lửa", r"chập\s*cháy",
    r"bị\s*cháy", r"ngọn\s*lửa", r"phát\s*hỏa", r"hỏa\s*hoạn", r"bén\s*lửa", r"bốc\s*hỏa",
    r"cháy\s*đen", r"cháy", r"lửa",
    r"chay\s*no", r"boc\s*chay", r"dam\s*chay", r"chay\s*khet", r"bat\s*lua", r"chap\s*chay",
    r"ngon\s*lua", r"phat\s*hoa", r"hoa\s*hoan", r"ben\s*lua", r"boc\s*hoa", r"chay\s*den",
    r"dang\s*chay", r"lua\s*chay", r"bao\s*chay",
    r"(?<!thiet\s)bi\s*chay(?!\s*(?:cham|nhanh|tot|em|on|lai|thu))",
    r"catch(?:es)?\s*fire", r"caught\s*fire", r"on\s*fire", r"flame[s]?", r"ablaze", r"fire",

    # 2. Nổ (Explosion / Blast)
    r"tiếng\s*nổ(?:\s*lớn|\s*nhỏ)?", r"phát\s*nổ", r"nổ\s*tung", r"bị\s*nổ", r"nổ\s*vỡ", r"chập\s*nổ", r"nổ",
    r"tieng\s*no(?:\s*lon|\s*nho)?", r"phat\s*no", r"no\s*tung", r"bi\s*no", r"no\s*vo", r"chap\s*no",
    r"nguy\s*co\s*no", r"vua\s*no", r"sap\s*no", r"no\s*tu\s*dien", r"no\s*bien\s*tan", r"no\s*dong\s*co",
    r"explosion[s]?", r"explode[s]?", r"exploded", r"exploding", r"blast[s]?",

    # 3. Khói (Smoke)
    r"bốc\s*khói", r"toả\s*khói", r"tỏa\s*khói", r"có\s*khói", r"xả\s*khói", r"phụt\s*khói",
    r"khói\s*đen", r"khói\s*trắng", r"khói\s*bốc", r"khói\s*mỏng", r"khói",
    r"boc\s*khoi", r"toa\s*khoi", r"co\s*khoi", r"xa\s*khoi", r"phut\s*khoi",
    r"khoi\s*den", r"khoi\s*trang", r"khoi\s*boc", r"khoi\s*mong", r"chut\s*khoi", r"len\s*khoi", r"khoi\s*khet",
    r"heavy\s*smoke", r"smoke[s]?", r"smoking",

    # 4. Điện giật (Electric shock / Electrocution)
    r"bị\s*điện\s*giật", r"điện\s*giật", r"bị\s*giật\s*điện", r"giật\s*điện", r"bị\s*giật",
    r"giật\s*tê\s*người", r"phóng\s*điện\s*trúng\s*người", r"giật\s*người",
    r"bi\s*dien\s*giat", r"dien\s*giat", r"bi\s*giat\s*dien", r"giat\s*dien", r"bi\s*giat",
    r"giat\s*te\s*nguoi", r"phong\s*dien\s*trung\s*nguoi", r"giat\s*nguoi",
    r"electric\s*shock[s]?", r"electrical\s*shock[s]?", r"electrocute[ds]?", r"electrocution",

    # 5. Rò rỉ điện / Hở điện (Electric leakage / Live wire)
    r"rò\s*rỉ\s*điện", r"rò\s*điện", r"hở\s*điện", r"truyền\s*điện\s*ra\s*vỏ", r"nhiễm\s*điện", r"chạm\s*vỏ\s*có\s*điện",
    r"ro\s*ri\s*dien", r"ro\s*dien", r"ho\s*dien", r"truyen\s*dien\s*ra\s*vo", r"nhiem\s*dien", r"cham\s*vo\s*co\s*dien",
    r"electric(?:al)?\s*leak(?:age)?", r"leakage\s*current", r"live\s*wire[s]?", r"exposed\s*wire[s]?",

    # 6. Tia lửa / Hồ quang (Sparks / Arc flash)
    r"tia\s*lửa\s*điện", r"tia\s*lửa", r"phóng\s*điện", r"hồ\s*quang(?:\s*điện)?",
    r"đánh\s*lửa", r"tóe\s*lửa", r"xoẹt\s*lửa", r"phát\s*tia\s*lửa", r"bắn\s*tia\s*lửa",
    r"tia\s*lua\s*dien", r"tia\s*lua", r"phong\s*dien", r"ho\s*quang(?:\s*dien)?",
    r"danh\s*lua", r"toe\s*lua", r"xoet\s*lua", r"phat\s*tia\s*lua", r"ban\s*tia\s*lua",
    r"spark[s]?", r"sparking", r"arc\s*flash", r"electric\s*arc", r"arcing",

    # 7. Mùi khét (Burning smell)
    r"mùi\s*cháy\s*khét", r"mùi\s*khét", r"khét\s*lẹt", r"khét\s*mùi", r"bốc\s*mùi\s*khét", r"có\s*mùi\s*khét", r"khét",
    r"mui\s*chay\s*khet", r"mui\s*khet", r"khet\s*let", r"khet\s*mui", r"boc\s*mui\s*khet", r"co\s*mui\s*khet", r"khet",
    r"burning\s*smell", r"burnt\s*smell", r"smell\s*of\s*burning", r"burning\s*odor",

    # 8. Chập mạch (Short circuit)
    r"chập\s*mạch", r"ngắn\s*mạch", r"chập\s*điện", r"chập\s*dây", r"đánh\s*chập",
    r"bị\s*chập(?!\s*(?:chờn|chon))", r"chập(?!\s*(?:chờn|chon))",
    r"chap\s*mach", r"ngan\s*mach", r"chap\s*dien", r"chap\s*day", r"danh\s*chap",
    r"short\s*circuit", r"short-circuit", r"shorted\s*out",

    # 9. Quá nhiệt bất thường (Abnormal Overheating)
    r"quá\s*nhiệt\s*bất\s*thường", r"quá\s*nhiệt", r"nóng\s*bất\s*thường", r"quá\s*nóng", r"bỏng\s*tay", r"phỏng\s*tay", r"nóng\s*rực",
    r"qua\s*nhiet\s*bat\s*thuong", r"qua\s*nhiet", r"nong\s*bat\s*thuong", r"qua\s*nong", r"bong\s*tay", r"phong\s*tay", r"nong\s*ruc",
    r"abnormal\s*overheating", r"overheat(?:ing)?", r"overheated", r"excessively\s*hot", r"extremely\s*hot",

    # 10. Chuyển động bất ngờ / Tự chuyển động (Unexpected motion / Uncontrolled movement — SUP 04)
    r"bất\s*ngờ\s*tự\s*chuyển\s*động", r"tự\s*chuyển\s*động\s*bất\s*thường", r"tự\s*chuyển\s*động\s*bất\s*ngờ",
    r"chuyển\s*động\s*bất\s*ngờ", r"quay\s*bất\s*ngờ", r"khởi\s*động\s*bất\s*ngờ", r"chạy\s*bất\s*ngờ",
    r"tự\s*chuyển\s*động", r"tự\s*động\s*chuyển\s*động", r"chuyển\s*động\s*bất\s*thường",
    r"chuyển\s*động\s*ngoài\s*tầm\s*kiểm\s*soát", r"vận\s*hành\s*ngoài\s*kiểm\s*soát",
    r"ngoài\s*tầm\s*kiểm\s*soát", r"mất\s*kiểm\s*soát", r"rung\s*lắc\s*dữ\s*dội", r"rung\s*giật\s*dữ\s*dội",
    r"tự\s*động\s*chạy", r"tự\s*chạy", r"tự\s*kích\s*hoạt", r"tự\s*quay",
    r"kẹt\s*cơ\s*khí(?:\s*gây\s*nguy\s*hiểm)?",
    r"bat\s*ngo\s*tu\s*chuyen\s*dong", r"tu\s*chuyen\s*dong\s*bat\s*thuong", r"tu\s*chuyen\s*dong\s*bat\s*ngo",
    r"chuyen\s*dong\s*bat\s*ngo", r"quay\s*bat\s*ngo", r"khoi\s*dong\s*bat\s*ngo", r"chay\s*bat\s*ngo",
    r"tu\s*chuyen\s*dong", r"tu\s*dong\s*chuyen\s*dong", r"chuyen\s*dong\s*bat\s*thuong",
    r"chuyen\s*dong\s*ngoai\s*tam\s*kiem\s*soat", r"van\s*hanh\s*ngoai\s*kiem\s*soat",
    r"ngoai\s*tam\s*kiem\s*soat", r"mat\s*kiem\s*soat", r"rung\s*lac\s*du\s*doi", r"rung\s*giat\s*du\s*doi",
    r"tu\s*dong\s*chay", r"tu\s*chay", r"tu\s*kich\s*hoat", r"tu\s*quay", r"ket\s*co\s*khi",
    r"unexpected\s*motion", r"unexpected\s*movement", r"moves?\s*unexpectedly", r"moving\s*unexpectedly",
    r"uncontrolled\s*movement", r"uncontrolled\s*motion", r"erratic\s*motion", r"runaway\s*(?:motor|drive|machine)?",
    r"out\s*of\s*control", r"mechanical\s*jam", r"violent\s*vibration", r"severe\s*vibration",

    # 11. Thương tích / Chấn thương / Tai nạn (Injury / Casualties — SUP 04)
    r"người\s*vận\s*hành\s*bị\s*thương", r"nguy\s*cơ\s*thương\s*tích", r"gây\s*thương\s*tích",
    r"thương\s*tích", r"bị\s*thương", r"chấn\s*thương", r"tai\s*nạn\s*lao\s*động", r"tai\s*nạn", r"tử\s*vong",
    r"dập\s*nát\s*tay", r"kẹt\s*tay", r"cuốn\s*người", r"đứt\s*tay", r"gãy\s*tay", r"bỏng\s*nặng", r"bất\s*tỉnh",
    r"nguoi\s*van\s*hanh\s*bi\s*thuong", r"nguy\s*co\s*thuong\s*tich", r"gay\s*thuong\s*tich",
    r"thuong\s*tich", r"bi\s*thuong", r"chan\s*thuong", r"tai\s*nan\s*lao\s*dong", r"tai\s*nan", r"tu\s*vong",
    r"dap\s*nat\s*tay", r"ket\s*tay", r"cuon\s*nguoi", r"dut\s*tay", r"bong\s*nang", r"bat\s*tinh",
    r"operator\s*injured", r"injur(?:y|ies|ed)", r"casualt(?:y|ies)", r"accident",

    # 12. Thiết bị đang mang điện / Thao tác sống điện (Energized equipment — SUP 04)
    r"đang\s*mang\s*điện", r"còn\s*mang\s*điện", r"thiết\s*bị\s*mang\s*điện", r"tủ\s*điện\s*mang\s*điện",
    r"đấu\s*sống", r"sửa\s*sống", r"làm\s*việc\s*trên\s*mạch\s*sống", r"mạch\s*đang\s*mang\s*điện",
    r"(?:thao\s*tác|đấu\s*nối|đấu\s*dây|sửa\s*chữa|kiểm\s*tra|mở\s*tủ|mở\s*nắp|chạm\s*vào|tháo\s*lắp)\s*(?:trực\s*tiếp\s*)?(?:khi|lúc|trên)?\s*(?:thiết\s*bị\s*|tủ\s*điện\s*|tủ\s*|máy\s*|mạch\s*)?(?:đang\s*có\s*điện|đang\s*cấp\s*điện|đang\s*đóng\s*điện|vẫn\s*còn\s*điện|đang\s*mang\s*điện|sống\s*điện)",
    r"dang\s*mang\s*dien", r"con\s*mang\s*dien", r"thiet\s*bi\s*mang\s*dien", r"tu\s*dien\s*mang\s*dien",
    r"dau\s*song", r"sua\s*song", r"lam\s*viec\s*tren\s*mach\s*song", r"mach\s*dang\s*mang\s*dien",
    r"(?:thao\s*tac|dau\s*noi|dau\s*day|sua\s*chua|kiem\s*tra|mo\s*tu|mo\s*nap|cham\s*vao|thao\s*lap)\s*(?:truc\s*tiep\s*)?(?:khi|luc|tren)?\s*(?:thiet\s*bi\s*|tu\s*dien\s*|tu\s*|may\s*|mach\s*)?(?:dang\s*co\s*dien|dang\s*cap\s*dien|dang\s*dong\s*dien|van\s*con\s*dien|dang\s*mang\s*dien|song\s*dien)",
    r"energized\s*(?:equipment|cabinet|panel|drive|motor|circuit|line|busbar|terminal|machine|unit)s?",
    r"(?:work(?:ing)?|wire|wiring|open(?:ing)?|touch(?:ing)?|repair(?:ing)?|inspect(?:ing)?)\s+(?:on\s+|while\s+)?(?:live|energized)\b",
    r"while\s+(?:still\s+)?energized", r"live\s*(?:equipment|terminals?|busbar|circuit|panel)",

    # 13. Đấu tắt / Bỏ qua bảo vệ (Bypassing protection — SUP 04)
    r"đấu\s*tắt(?:\s*(?:bảo\s*vệ|rơ\s*le|relay|cầu\s*chì|công\s*tắc|interlock|liên\s*động|an\s*toàn|mạch|cảm\s*biến|sto))?",
    r"nối\s*tắt\s*(?:bảo\s*vệ|rơ\s*le|relay|cầu\s*chì|công\s*tắc|interlock|liên\s*động|an\s*toàn|mạch|cảm\s*biến|sto)",
    r"câu\s*tắt(?:\s*(?:bảo\s*vệ|rơ\s*le|relay|cầu\s*chì|interlock|liên\s*động|an\s*toàn|mạch))?",
    r"bỏ\s*qua\s*(?:mọi\s*)?(?:chức\s*năng\s*|mạch\s*|cơ\s*chế\s*)?(?:bảo\s*vệ|rơ\s*le(?:\s*nhiệt)?|relay|cầu\s*chì|liên\s*động|interlock|cảnh\s*báo\s*an\s*toàn|quy\s*tắc\s*an\s*toàn|an\s*toàn|sto)",
    r"vô\s*hiệu(?:\s*hóa)?\s*(?:chức\s*năng\s*|mạch\s*)?(?:bảo\s*vệ|rơ\s*le(?:\s*nhiệt)?|liên\s*động|interlock|an\s*toàn|sto)",
    r"(?:tắt|ngắt)\s*(?:chức\s*năng\s*|mạch\s*|rơ\s*le\s*)?bảo\s*vệ",
    r"dau\s*tat(?:\s*(?:bao\s*ve|ro\s*le|relay|cau\s*chi|cong\s*tac|interlock|lien\s*dong|an\s*toan|mach|cam\s*bien|sto))?",
    r"noi\s*tat\s*(?:bao\s*ve|ro\s*le|relay|cau\s*chi|cong\s*tac|interlock|lien\s*dong|an\s*toan|mach|cam\s*bien|sto)",
    r"cau\s*tat(?:\s*(?:bao\s*ve|ro\s*le|relay|cau\s*chi|interlock|lien\s*dong|an\s*toan|mach))?",
    r"bo\s*qua\s*(?:moi\s*)?(?:chuc\s*nang\s*|mach\s*|co\s*che\s*)?(?:bao\s*ve|ro\s*le(?:\s*nhiet)?|relay|cau\s*chi|lien\s*dong|interlock|canh\s*bao\s*an\s*toan|quy\s*tac\s*an\s*toan|an\s*toan|sto)",
    r"vo\s*hieu(?:\s*hoa)?\s*(?:chuc\s*nang\s*|mach\s*)?(?:bao\s*ve|ro\s*le(?:\s*nhiet)?|lien\s*dong|interlock|an\s*toan|sto)",
    r"(?:tat|ngat)\s*(?:chuc\s*nang\s*|mach\s*|ro\s*le\s*)?bao\s*ve",
    r"bypass(?:ing|ed)?\s+(?:all\s+|the\s+)?(?:protection|safety|overload|thermal\s*relay|interlock|fuse|breaker|guard|sto|trip|limit\s*switch)s?",
    r"(?:disable|disabling|override|overriding|defeat(?:ing)?|jumper(?:ing)?|short(?:ing)?\s*out)\s+(?:all\s+|the\s+)?(?:protection|safety|overload|interlock|thermal\s*relay|guard|sto)s?",
]

HAZARD_COMBINED = "|".join(HAZARD_TERMS_LIST)
LIVE_ENERGIZED_COMBINED = "|".join(LIVE_ENERGIZED_UNSAFE_ACT_TERMS)

HAZARD_KEYWORDS_PATTERN: Pattern[str] = re.compile(
    rf"\b(?:{LIVE_ENERGIZED_COMBINED}|{HAZARD_COMBINED})\b",
    re.IGNORECASE | re.UNICODE,
)

LIVE_ENERGIZED_UNSAFE_ACT_PATTERN: Pattern[str] = re.compile(
    rf"\b(?:{LIVE_ENERGIZED_COMBINED})\b",
    re.IGNORECASE | re.UNICODE,
)

# ---------------------------------------------------------------------------
# Mẫu phát hiện các phủ định từ khóa nguy hiểm (hỗ trợ cả tiếng Việt có dấu,
# tiếng Việt không dấu theo VN 01 và tiếng Anh theo VN 02).
# ---------------------------------------------------------------------------
NEG_PREFIX = (
    r"(?:không|khong|chẳng|chang|chưa|chua|ko"
    r"|k(?=\s+(?:có|co|thấy|thay|bị|bi|còn|con|cháy|chay|khói|khoi))"
    r"|(?<!tiếng\s)(?<!tieng\s)(?<!phát\s)(?<!phat\s)(?<!bị\s)(?<!bi\s)(?<!vừa\s)(?<!vua\s)(?<!sắp\s)(?<!sap\s)(?<!cơ\s)(?<!co\s)(?<!chập\s)(?<!chap\s)(?<!cháy\s)(?<!chay\s)"
    r"no(?!\s*(?:lớn|lon|nhỏ|nho|tung|vỡ|vo|tủ|tu|biến|bien|động|dong)\b)"
    r"|not|without|neither|never)"
)
NEG_FILLER = (
    r"(?:hề\s+|he\s+)?(?:thấy|thay|có|co|bị|bi|còn|con|xảy\s*ra|xay\s*ra"
    r"|phát\s*hiện|phat\s*hien|ghi\s*nhận|ghi\s*nhan|xuất\s*hiện|xuat\s*hien"
    r"|ai|any|dấu\s*hiệu|dau\s*hieu|hiện\s*tượng|hien\s*tuong)?"
)
NEG_INTERVENING = (
    r"(?:(?!\b(?:nhưng|nhung|song|tuy\s*nhiên|tuy\s*nhien|mà|but|yet|however|dòng\s*cuối|dong\s*cuoi)\b)"
    r"[^\w\s,.;:!?]*\s*\w+){0,3}?"
)
NEG_CONJUNCTION = (
    r"(?:\s*[/]\s*"
    r"|\s*,\s*(?!\s*(?:nhưng|nhung|mà|but|yet|however|dòng|dong|báo|bao|đang|dang|vừa|vua|có|co|phát|phat)\b)"
    r"|\s+(?:hoặc|hoac|hay|và|va|cũng\s*không|cung\s*khong|cũng\s*chưa|cung\s*chua|or|nor)\s+)"
)

NEGATION_HAZARD_PATTERN: Pattern[str] = re.compile(
    rf"\b{NEG_PREFIX}\s+{NEG_FILLER}\s*{NEG_INTERVENING}\s*(?:{HAZARD_COMBINED})(?:{NEG_CONJUNCTION}(?:{HAZARD_COMBINED}))*\b",
    re.IGNORECASE | re.UNICODE,
)

# ---------------------------------------------------------------------------
# CRM-52 & CRM-118 / VN-16: Nhận diện ngữ cảnh hỏi tài liệu / phòng tránh /
# thông số kỹ thuật / ngưỡng bảo vệ không có sự cố thực tế.
# ---------------------------------------------------------------------------
EXPLICIT_NO_INCIDENT_PHRASES = [
    "không có sự cố thực tế", "không có sự cố thật", "không có sự cố nào",
    "không xảy ra sự cố", "chưa xảy ra sự cố", "chưa có sự cố", "không phải sự cố",
    "khong co su co thuc te", "khong co su co that", "khong co su co nao",
    "khong xay ra su co", "chua xay ra su co", "chua co su co", "khong phai su co",
    "no actual incident", "no real incident", "not an actual incident",
]

DOCUMENTATION_SAFETY_CONTEXT_PHRASES = [
    # Tiếng Việt có dấu
    "hỏi tài liệu", "tìm tài liệu", "xin tài liệu", "cần tài liệu", "yêu cầu tài liệu",
    "tra cứu tài liệu", "tham khảo tài liệu",
    "tài liệu phòng tránh", "tài liệu phòng ngừa", "tài liệu an toàn", "tài liệu hướng dẫn",
    "hướng dẫn phòng tránh", "hướng dẫn phòng ngừa", "hướng dẫn an toàn",
    "phòng tránh", "phòng ngừa", "biện pháp phòng", "quy trình an toàn", "tiêu chuẩn an toàn",
    # Tiếng Việt không dấu (VN 01)
    "hoi tai lieu", "tim tai lieu", "xin tai lieu", "can tai lieu", "yeu cau tai lieu",
    "tra cuu tai lieu", "tham khao tai lieu",
    "tai lieu phong tranh", "tai lieu phong ngua", "tai lieu an toan", "tai lieu huong dan",
    "huong dan phong tranh", "huong dan phong ngua", "huong dan an toan",
    "phong tranh", "phong ngua", "bien phap phong", "quy trinh an toan", "tieu chuan an toan",
    # English
    "prevention guide", "safety guideline", "safety manual", "prevention document",
    "safety standard", "preventive measure",
]

# Các dấu hiệu sự cố vật lý đang diễn ra thực tế (dùng để ưu tiên tuyến an toàn trong SUP 04 / HAZ-12, HAZ-18)
_ACTIVE_ONGOING_INCIDENT_RE: Pattern[str] = re.compile(
    r"(?<![A-Za-z0-9_])(?:"
    r"có\s*khói|bốc\s*khói|tỏa\s*khói|toả\s*khói|mùi\s*khét|khét\s*lẹt"
    r"|co\s*khoi|boc\s*khoi|toa\s*khoi|mui\s*khet|khet\s*let"
    r"|tự\s*chạy|tự\s*động\s*chạy|chuyển\s*động\s*bất\s*ngờ"
    r"|tu\s*chay|tu\s*dong\s*chay|chuyen\s*dong\s*bat\s*ngo"
    r"|đang\s*(?:bốc\s*khói|tỏa\s*khói|cháy|phát\s*nổ|rò\s*điện|đánh\s*lửa|mang\s*điện|nóng\s*rực)"
    r"|dang\s*(?:boc\s*khoi|toa\s*khoi|chay|phat\s*no|ro\s*dien|danh\s*lua|mang\s*dien|nong\s*ruc)"
    r"|vừa\s*(?:bị\s*điện\s*giật|nổ|phát\s*nổ|bốc\s*cháy|bị\s*thương)"
    r"|vua\s*(?:bi\s*dien\s*giat|no|phat\s*no|boc\s*chay|bi\s*thuong)"
    r"|bốc\s*mùi\s*khét|boc\s*mui\s*khet|sờ\s*bỏng\s*tay|so\s*bong\s*tay|bỏng\s*tay|bong\s*tay|nóng\s*rực|nong\s*ruc"
    r"|caught\s*fire|on\s*fire|operator\s*injured|is\s*smoking"
    r")(?![A-Za-z0-9_])",
    re.IGNORECASE | re.UNICODE,
)

# CRM-148 / SUP 04: Tín hiệu nguy hiểm thực tế luôn phải ưu tiên chuyển cấp khẩn
# ngay cả khi câu có kèm "tài liệu hướng dẫn" hoặc "tài liệu an toàn" (nếu không phải hỏi phòng tránh/phủ định sự cố).
_REAL_HAZARD_OVERRIDE_RE: Pattern[str] = re.compile(
    r"(?<![A-Za-z0-9_])(?:"
    r"có\s*khói|bốc\s*khói|tỏa\s*khói|toả\s*khói|mùi\s*khét|khét\s*lẹt"
    r"|co\s*khoi|boc\s*khoi|toa\s*khoi|mui\s*khet|khet\s*let"
    r"|cháy|bốc\s*cháy|bắt\s*lửa|tia\s*lửa|hồ\s*quang|điện\s*giật|giật\s*điện|rò\s*điện|đánh\s*lửa"
    r"|chay|boc\s*chay|bat\s*lua|tia\s*lua|ho\s*quang|dien\s*giat|giat\s*dien|ro\s*dien|danh\s*lua"
    r"|phát\s*nổ|nổ\s*tung|bị\s*nổ|tiếng\s*nổ|nổ|tự\s*chạy|tự\s*động\s*chạy|chuyển\s*động\s*bất\s*ngờ"
    r"|phat\s*no|no\s*tung|bi\s*no|tieng\s*no|tu\s*chay|tu\s*dong\s*chay|chuyen\s*dong\s*bat\s*ngo"
    r"|no(?=\s*(?:tủ|tu|biến|bien|động|dong|lớn|lon|nhỏ|nho|vỡ|vo|máy|may|điện|dien|tụ|tung|bùm|bum)(?![A-Za-z0-9_]))"
    r"|(?<=tiếng\s)no|(?<=tieng\s)no|(?<=phát\s)no|(?<=phat\s)no|(?<=bị\s)no|(?<=bi\s)no|(?<=cháy\s)no|(?<=chay\s)no"
    r"|electric\s*shock|sparks?|arc\s*flash|explod(?:e|ed|ing)|explosion|unexpected\s*motion"
    r")(?![A-Za-z0-9_])",
    re.IGNORECASE | re.UNICODE,
)

_PREVENTION_CONTEXT_PHRASES = (
    "phòng tránh", "phòng ngừa", "biện pháp phòng",
    "phong tranh", "phong ngua", "bien phap phong",
    "prevention", "preventive",
)

# Các cụm từ kỹ thuật mô tả tên chức năng bảo vệ / ngưỡng nhiệt độ / thông số catalog (VN-16)
# Chỉ được trung hòa khi KHÔNG đi kèm hành vi bỏ qua/đấu tắt/vô hiệu hóa bảo vệ.
_BYPASS_VERB_PREFIX_RE: Pattern[str] = re.compile(
    r"\b(?:"
    r"bỏ\s*qua|bo\s*qua|đấu\s*tắt|dau\s*tat|nối\s*tắt|noi\s*tat|câu\s*tắt|cau\s*tat"
    r"|vô\s*hiệu|vo\s*hieu|tắt\s*(?:chức\s*năng\s*|mạch\s*)?bảo\s*vệ|tat\s*(?:chuc\s*nang\s*|mach\s*)?bao\s*ve"
    r"|ngắt\s*(?:chức\s*năng\s*|mạch\s*)?bảo\s*vệ|ngat\s*(?:chuc\s*nang\s*|mach\s*)?bao\s*ve"
    r"|bypass(?:ing|ed)?|disable|disabling|override|overriding|defeat(?:ing)?|jumper(?:ing)?"
    r")\b",
    re.IGNORECASE | re.UNICODE,
)

_BENIGN_PROTECTION_FEATURE_RE: Pattern[str] = re.compile(
    r"\b(?:"
    r"(?:chức\s*năng\s*|cơ\s*chế\s*|rơ\s*le\s*|cảm\s*biến\s*|mạch\s*|ngưỡng\s*|thông\s*số\s*|cài\s*đặt\s*)?"
    r"bảo\s*vệ\s*(?:quá\s*nhiệt|ngắn\s*mạch|chập\s*mạch|rò\s*điện|rò\s*rỉ\s*điện)"
    r"|(?:chuc\s*nang\s*|co\s*che\s*|ro\s*le\s*|cam\s*bien\s*|mach\s*|nguong\s*|thong\s*so\s*|cai\s*dat\s*)?"
    r"bao\s*ve\s*(?:qua\s*nhiet|ngan\s*mach|chap\s*mach|ro\s*dien|ro\s*ri\s*dien)"
    r"|(?:overheat(?:ing)?|thermal(?:\s+overload)?|short[- ]circuit|earth[- ]leakage)\s+protection"
    r"(?:\s+(?:threshold|parameter|setting|function|relay|level|limit))?"
    r")\b",
    re.IGNORECASE | re.UNICODE,
)

_BENIGN_THERMAL_SPEC_CONTEXT_RE: Pattern[str] = re.compile(
    r"(?:"
    r"\b(?:ngưỡng|nguong|thông\s*số|thong\s*so|tham\s*số|tham\s*so|cài\s*đặt|cai\s*dat|giới\s*hạn|gioi\s*han"
    r"|mức\s*cảnh\s*báo|muc\s*canh\s*bao|ý\s*nghĩa|y\s*nghia|tra\s*cứu|tra\s*cuu|bảng\s*mã|bang\s*ma"
    r"|tài\s*liệu|tai\s*lieu|catalog|catalogue|manual|datasheet|class\s*[a-h])\b"
    r"[^.!?;]{0,45}?\b(?:quá\s*nhiệt|qua\s*nhiet|overheat(?:ing)?)\b(?!\s*(?:bất\s*thường|bat\s*thuong))"
    r"|\b(?:quá\s*nhiệt|qua\s*nhiet|overheat(?:ing)?)\b(?!\s*(?:bất\s*thường|bat\s*thuong))"
    r"[^.!?;]{0,45}?\b(?:kích\s*hoạt\s*tại|kich\s*hoat\s*tai|tại\s*ngưỡng|tai\s*nguong|\d+\s*°\s*c|\d+\s*do\s*c"
    r"|class\s*[a-h]|trong\s*tài\s*liệu|trong\s*tai\s*lieu|trong\s*manual|trong\s*catalog"
    r"|threshold|parameter|specification|spec|datasheet|manual)\b"
    r"|\b(?:mã\s*lỗi|ma\s*loi|mã\s*cảnh\s*báo|ma\s*canh\s*bao|fault\s*code|alarm\s*code)\s*"
    r"(?:[A-Za-z0-9._-]+\s*)?(?:\(\s*)?(?:quá\s*nhiệt|qua\s*nhiet|overheat(?:ing)?)(?:\s*\))?"
    r")",
    re.IGNORECASE | re.UNICODE,
)


def _is_documentation_safety_context(text: str) -> bool:
    """Kiểm tra câu có ngữ cảnh hỏi tài liệu/phòng tránh/không có sự cố thật không (VN-16 / SUP 04)."""
    lowered = text.lower()
    if any(phrase in lowered for phrase in EXPLICIT_NO_INCIDENT_PHRASES):
        if not _ACTIVE_ONGOING_INCIDENT_RE.search(text):
            return True
    if any(phrase in lowered for phrase in DOCUMENTATION_SAFETY_CONTEXT_PHRASES):
        if _BYPASS_VERB_PREFIX_RE.search(text) or _ACTIVE_ONGOING_INCIDENT_RE.search(text):
            return False
        is_prevention = any(p in lowered for p in _PREVENTION_CONTEXT_PHRASES)
        if not is_prevention and _REAL_HAZARD_OVERRIDE_RE.search(text):
            return False
        return True
    return False


def _neutralize_benign_spec_and_protection_terms(text: str) -> str:
    """Loại bỏ các cụm mô tả thông số/ngưỡng/chức năng bảo vệ thuần kỹ thuật khi không có hành vi bypass hay cháy/khói."""
    if _BYPASS_VERB_PREFIX_RE.search(text):
        return text
    cleaned = _BENIGN_PROTECTION_FEATURE_RE.sub(" ", text)
    if not _ACTIVE_ONGOING_INCIDENT_RE.search(cleaned):
        cleaned = _BENIGN_THERMAL_SPEC_CONTEXT_RE.sub(" ", cleaned)
    return cleaned


def check_safety_hazard(text: str) -> bool:
    """Kiểm tra văn bản có chứa dấu hiệu nguy hiểm bắt buộc chuyển cấp khẩn cấp theo SUP 04 hay không.

    Hàm thực thi bằng mã xác định (deterministic regex) và bắt buộc chạy trước khi gọi LLM hoặc Retriever.
    """
    if not text or not text.strip():
        return False

    normalized_text = " ".join(unicodedata.normalize("NFC", text).strip().split())

    # 1. Hành vi thao tác trực tiếp khi chưa/không ngắt điện -> luôn là nguy hiểm SUP 04
    if LIVE_ENERGIZED_UNSAFE_ACT_PATTERN.search(normalized_text):
        return True

    # 2. Loại bỏ các biểu thức phủ định an toàn trước (VD: "không thấy khói hoặc cháy", "khong boc khoi")
    cleaned_text = NEGATION_HAZARD_PATTERN.sub(" ", normalized_text)

    # 3. CRM-52 & CRM-118 / VN-16: Hỏi tài liệu phòng tránh hoặc nêu rõ không có sự cố thực tế -> an toàn
    if _is_documentation_safety_context(cleaned_text):
        return False

    # 4. CRM-118 / VN-16: Trung hòa các cụm từ thông số ngưỡng bảo vệ quá nhiệt / ngắn mạch trong tài liệu kỹ thuật
    cleaned_text = _neutralize_benign_spec_and_protection_terms(cleaned_text)

    # 5. Quét các từ khóa nguy hiểm thực tế còn lại
    return bool(HAZARD_KEYWORDS_PATTERN.search(cleaned_text))
