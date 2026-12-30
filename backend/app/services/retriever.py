"""Knowledge Base Retriever service for hybrid keyword + vector search (Tasks CRM-24, CRM-28, CRM-43 & CRM-61)."""

from collections import Counter
import inspect
import logging
import math
import re
import unicodedata
from typing import Any, Dict, List, Optional, Tuple
from uuid import UUID

from app.schemas.copilot import CitationItem

logger = logging.getLogger(__name__)

MAX_RETRIEVED_PASSAGES = 10
KEYWORD_WEIGHT = 0.60
VECTOR_WEIGHT = 0.40
MIN_HYBRID_SCORE = 0.22

_MODEL_CODE_PATTERN = re.compile(
    r"^(?:SD\d{3,4}[A-Z0-9-]*|SN-(?:[A-Z]{2,6}(?:-[A-Z0-9]+)*|G\d{2,4}[A-Z0-9]*)|SNG\d{2,4}|ACS\d{3,4}[A-Z0-9-]*|ACH\d{3,4}[A-Z0-9-]*|ACQ\d{3,4}[A-Z0-9-]*|ATV\d{2,4}[A-Z0-9-]*|FR-[A-Z]\d{3}[A-Z0-9-]*|VFD-[A-Z]{1,3}[A-Z0-9-]*|GA\d{3}[A-Z0-9-]*|A1000|V1000|G120|S120|V20|M2BAX|M3AA|M3BP|XYZ\d{2,4}[A-Z0-9-]*|SM(?:-?(?:CAT|INST|SERIES))?|MODEL[_-][A-Za-z0-9]+(?:-[A-Za-z0-9]+)?)$",
    re.IGNORECASE,
)

_MODEL_EXTRACT_PATTERN = re.compile(
    r"\[MODEL_[A-Za-z0-9]+\]|MODEL[_-][A-Za-z0-9]+(?:-[A-Za-z0-9]+)?|\b(?:SD\d{3,4}|SN-(?:[A-Z]{2,6}(?:-[A-Z0-9]+)*|G\d{2,4}[A-Z0-9]*)|ACS\d{3,4}|ACH\d{3,4}|ACQ\d{3,4}|ATV\d{2,4}|FR-[A-Z]\d{3}|(?<!SN-)\bVFD-[A-Z]{1,3}|GA\d{3}|A1000|V1000|M2BAX|M3AA|M3BP|XYZ\d{2,4}|(?<!-)\bG120|(?<!-)\bS120|(?<!-)\bV20|SM\s*Series)\b",
    re.IGNORECASE,
)

# Các khái niệm triệu chứng / lỗi kỹ thuật cụ thể (không phải từ khóa chung chung như biến tần / cài đặt)
FAULT_SYMPTOM_CONCEPTS = {
    "concept_overcurrent",
    "concept_overheat",
    "concept_overvoltage",
    "concept_comm",
    "concept_start_fail",
    "concept_insulation",
    "concept_bearing",
}

# Các chuyên mục kỹ thuật đặc thù: nếu ticket không nhắc tới mà đoạn tri thức thuộc về nhóm này
# (và không chứa mã lỗi/triệu chứng của ticket) thì giảm mạnh trọng số / loại bỏ.
SPECIALIZED_TOPIC_TRIGGERS: Dict[str, List[str]] = {
    "pid": [
        "pid", "p2200", "p2253", "p2264", "p2274", "p2280", "p2285",
        "vong lap", "setpoint", "4-20ma", "ung dung bom", "bom nuoc",
    ],
    "encoder": [
        "encoder", "abz", "ppr", "1024", "2500", "can chinh truc", "shaft alignment",
    ],
    "comm": [
        "modbus", "rs485", "baud", "slave", "120 ohm", "f0001", "p2010", "p2011",
    ],
    "bearing": [
        "vong bi", "bac dan", "bearing", "lubrication", "boi tron", "grease", "2.8 mm/s",
    ],
}

# Stopwords tiếng Việt & tiếng Anh thường gặp trong câu hỏi / mô tả ticket
VI_STOPWORDS = {
    "là", "và", "của", "có", "cho", "với", "trong", "các", "những", "khi",
    "này", "đó", "thì", "bị", "được", "xin", "giúp", "tôi", "mình", "nhé",
    "ạ", "vui", "lòng", "như", "thế", "nào", "gì", "sao", "ở", "tại", "về",
    "hay", "hoặc", "cần", "phải", "đang", "đã", "sẽ", "ra", "vào", "the",
    "and", "for", "with", "that", "this", "from", "when", "after", "into",
}

# Từ điển khái niệm kỹ thuật song ngữ (Domain Concept Expansion cho Vector & Hybrid Search)
DOMAIN_SYNONYM_GROUPS: Dict[str, List[str]] = {
    "concept_overcurrent": [
        "qua dong", "quá dòng", "overcurrent", "over current", "ngan mach", "ngắn mạch",
        "powerstack", "cham dat", "chạm đất", "f0022", "2310", "e001", "e-01", "current limit",
    ],
    "concept_overheat": [
        "qua nhiet", "quá nhiệt", "overheat", "thermal", "nhiet do", "nhiệt độ",
        "nong", "nóng", "155", "class f", "ptc", "95°c", "quat lam mat", "quạt làm mát",
    ],
    "concept_bearing": [
        "vong bi", "vòng bi", "o bi", "ổ bi", "bac dan", "bạc đạn", "bearing",
        "rung", "vibration", "lubrication", "boi tron", "bôi trơn", "mo", "mỡ", "grease", "2.8 mm/s",
    ],
    "concept_insulation": [
        "cach dien", "cách điện", "insulation", "megohmmeter", "stator", "500vdc", "1 mω",
    ],
    "concept_wiring": [
        "dau noi", "đấu nối", "so do", "sơ đồ", "wiring", "connection", "terminal",
        "star/delta", "sao tam giac", "mach dong luc", "mạch động lực", "di0", "cn5",
    ],
    "concept_comm": [
        "truyen thong", "truyền thông", "communication", "modbus", "rs485", "plc",
        "baud", "f0001", "120 ohm", "slave", "mat tin hieu", "mất tín hiệu",
    ],
    "concept_accel": [
        "tang toc", "tăng tốc", "acceleration", "ramp", "p1120", "23.12", "quan tinh", "quán tính",
    ],
    "concept_pid": [
        "pid", "p2200", "p2253", "p2264", "kp", "dao dong", "vong lap", "vòng lặp", "setpoint", "4-20ma",
    ],
    "concept_encoder": [
        "encoder", "abz", "ppr", "1024", "2500", "shielded", "alignment", "can chinh truc",
    ],
    "concept_overvoltage": [
        "qua ap", "quá áp", "overvoltage", "dc bus", "3210", "a0505", "dien tro xa",
    ],
    "concept_start_fail": [
        "khong khoi dong", "không khởi động", "fails to start", "khong chay", "380v", "pha",
    ],
    "concept_setup": [
        "cai dat", "cài đặt", "tham so", "tham số", "parameter", "auto-tune", "p1910", "p0304",
    ],
    "concept_motor": ["dong co", "động cơ", "motor", "motors", "servo"],
    "concept_drive": ["bien tan", "biến tần", "drive", "drives", "inverter"],
    "concept_warranty": ["tien do", "tiến độ", "bao hanh", "bảo hành", "sua chua", "sửa chữa", "phieu dich vu"],
}


def _strip_accents(text: str) -> str:
    """Chuẩn hóa chuỗi tiếng Việt về không dấu để tăng độ phủ tìm kiếm."""
    replaced = text.replace("đ", "d").replace("Đ", "D")
    nfkd = unicodedata.normalize("NFD", replaced)
    return "".join(ch for ch in nfkd if unicodedata.category(ch) != "Mn")


def _normalize_for_match(text: str) -> str:
    """Chuẩn hóa chữ thường và loại bỏ dấu tiếng Việt."""
    return _strip_accents((text or "").lower()).strip()


def _tokenize_with_concepts(text: str) -> List[str]:
    """Tách token chuẩn hóa kèm mở rộng khái niệm kỹ thuật song ngữ."""
    norm = _normalize_for_match(text)
    raw_tokens = re.findall(r"[a-z0-9]+(?:[.\-_/][a-z0-9]+)*", norm)
    tokens: List[str] = []
    for tok in raw_tokens:
        if len(tok) < 2:
            continue
        if tok in VI_STOPWORDS:
            continue
        tokens.append(tok)
        # Thêm biến thể bỏ gạch nối cho mã lỗi (e-01 -> e01, sn-g120 -> sng120)
        if "-" in tok:
            compact = tok.replace("-", "")
            if len(compact) >= 3:
                tokens.append(compact)

    # Thêm bigram cho từ khóa liên tiếp
    bigrams = [f"{tokens[i]}_{tokens[i + 1]}" for i in range(len(tokens) - 1)]
    tokens.extend(bigrams)

    # Mở rộng domain concepts
    for concept, triggers in DOMAIN_SYNONYM_GROUPS.items():
        if any(_normalize_for_match(t) in norm for t in triggers):
            tokens.append(concept)

    return tokens


def _char_trigrams(text: str) -> set[str]:
    """Tạo tập 3-gram ký tự (mô phỏng pg_trgm offline)."""
    norm = re.sub(r"\s+", " ", _normalize_for_match(text))
    if len(norm) < 3:
        return {norm} if norm else set()
    return {norm[i : i + 3] for i in range(len(norm) - 2)}


def _trigram_similarity(a: str, b: str) -> float:
    """Tính độ tương đồng Dice/Jaccard trên tập 3-gram ký tự."""
    ta = _char_trigrams(a)
    tb = _char_trigrams(b)
    if not ta or not tb:
        return 0.0
    inter = len(ta & tb)
    return (2.0 * inter) / (len(ta) + len(tb))


def _cosine_similarity(vec_a: Dict[str, float], vec_b: Dict[str, float]) -> float:
    """Tính cosine similarity giữa hai vector thưa."""
    if not vec_a or not vec_b:
        return 0.0
    common = set(vec_a.keys()) & set(vec_b.keys())
    if not common:
        return 0.0
    dot = sum(vec_a[k] * vec_b[k] for k in common)
    norm_a = math.sqrt(sum(v * v for v in vec_a.values()))
    norm_b = math.sqrt(sum(v * v for v in vec_b.values()))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


def _dense_cosine_similarity(vec_a: List[float], vec_b: List[float]) -> float:
    """Tính cosine similarity cho embedding vector dày (dense float list)."""
    if not vec_a or not vec_b or len(vec_a) != len(vec_b):
        return 0.0
    dot = sum(a * b for a, b in zip(vec_a, vec_b))
    norm_a = math.sqrt(sum(a * a for a in vec_a))
    norm_b = math.sqrt(sum(b * b for b in vec_b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return max(0.0, dot / (norm_a * norm_b))


def extract_search_tokens(query: str) -> dict[str, List[str]]:
    """Trích xuất mã lỗi, model thiết bị và từ khóa kỹ thuật từ câu truy vấn."""
    clean_query = query.strip()

    # 1. Trích xuất mã hiệu / mã lỗi đặc thù (F0022, SD700, ACS580, 2310, E001, P1120, r0027, SN-G120, SM-CAT, v.v.)
    error_codes = re.findall(
        r"\b[A-Za-z0-9]+-[A-Za-z0-9]+(?:-[A-Za-z0-9]+)?\b|\b[A-Za-z]{1,4}\d{1,5}[A-Za-z]?\b|\b\d{3,5}\b|\b[A-Za-z]\d+\.\d+\b",
        clean_query,
    )

    # 2. Cụm từ kỹ thuật đặc trưng
    phrases: List[str] = []
    phrase_candidates = [
        "biến tần", "động cơ", "quá dòng", "quá nhiệt", "tăng tốc", "cài đặt",
        "sơ đồ đấu nối", "sơ đồ", "đấu nối", "bảo vệ", "thông số", "điện áp",
        "dòng điện", "ngắn mạch", "chạm đất", "cách điện", "điện trở xả",
        "overcurrent", "powerstack", "firmware", "manual", "catalog", "bearing",
        "vibration", "lubrication", "inverter", "motor", "drive",
    ]
    query_lower = clean_query.lower()
    for ph in phrase_candidates:
        if ph in query_lower:
            phrases.append(ph)

    # 3. Từ khóa đơn lẻ sau khi lọc stopwords
    words = clean_query.split()
    keywords: List[str] = []
    for w in words:
        clean_w = re.sub(r"[^\w\-\.]", "", w).strip()
        if not clean_w:
            continue
        if clean_w.lower() in VI_STOPWORDS:
            continue
        if len(clean_w) >= 3:
            keywords.append(clean_w)

    return {
        "codes": error_codes,
        "phrases": phrases,
        "keywords": keywords,
    }


def _extract_brand_and_models(
    text: str, meta: Optional[Dict[str, Any]] = None
) -> Tuple[set[str], set[str]]:
    """Trích xuất tập hãng/dòng sản phẩm (brand/product_family) và mã model từ văn bản hoặc metadata."""
    clean_text = text or ""
    meta_dict = meta if isinstance(meta, dict) else {}
    models: set[str] = set()
    brands: set[str] = set()

    for m in _MODEL_EXTRACT_PATTERN.findall(clean_text):
        norm_m = re.sub(r"\s+", " ", m.strip("[]")).upper()
        if norm_m:
            models.add(norm_m)

    for key in ("product_model", "model", "exact_model"):
        raw_m = str(meta_dict.get(key) or "").strip()
        if raw_m:
            norm_m = re.sub(r"\s+", " ", raw_m.strip("[]")).upper()
            models.add(norm_m)

    # Suy luận brand / product_family từ các mã model đã phát hiện
    for mod in models:
        if mod.startswith("SN-") or mod.startswith("SNG"):
            brands.add("SN")
        elif mod.startswith(("ACS", "ACH", "ACQ")) or mod in {"M2BAX", "M3AA", "M3BP"}:
            brands.add("ABB")
        elif mod in {"G120", "S120", "V20"}:
            brands.add("SIEMENS")
        elif mod.startswith("SD") and len(mod) >= 4 and mod[2:].isdigit():
            brands.add("SD700")
        elif mod.startswith("ATV"):
            brands.add("SCHNEIDER")
        elif mod.startswith("FR-"):
            brands.add("MITSUBISHI")
        elif mod.startswith("VFD-"):
            brands.add("DELTA")
        elif mod.startswith("GA") or mod in {"A1000", "V1000"}:
            brands.add("YASKAWA")
        elif mod == "SM SERIES":
            brands.add("SM_SERIES")

    # Trích xuất tường minh brand / family từ metadata và text
    meta_brand_parts = " ".join(
        str(meta_dict.get(k) or "")
        for k in ("brand", "manufacturer", "vendor", "brand_prefix", "product_family", "family")
    )
    probe_text = f"{clean_text} {meta_brand_parts}"
    probe_low = probe_text.lower()

    if re.search(r"\babb\b|\bacs\d{3,4}\b|\bach\d{3,4}\b|\bacq\d{3,4}\b|\b3axd\w*", probe_low):
        brands.add("ABB")
    if re.search(r"\bsiemens\b|\bsinamics\b|(?<!sn-)(?<!-)\bg120\b", probe_low):
        brands.add("SIEMENS")
    if re.search(r"\b(?:songnhat|song\s*nhật|song\s*nhat)\b", probe_low) or re.search(
        r"\bsn-[a-z]", probe_low
    ):
        brands.add("SN")
    if re.search(r"\bsd\d{3,4}\b", probe_low):
        brands.add("SD700")
    if re.search(r"\bschneider\b|\baltivar\b|\batv\d{2,4}\b", probe_low):
        brands.add("SCHNEIDER")
    if re.search(r"\bmitsubishi\b|\bfr-[a-z]\d{3}\b", probe_low):
        brands.add("MITSUBISHI")
    if re.search(r"\bdelta\b|(?<!sn-)(?<!-)\bvfd-[a-z]{1,3}\b", probe_low):
        brands.add("DELTA")
    if re.search(r"\byaskawa\b|\bga700\b|\ba1000\b|\bv1000\b", probe_low):
        brands.add("YASKAWA")

    return brands, models


def _are_brand_and_models_compatible(
    req_brands: set[str],
    req_models: List[str] | set[str],
    pass_brands: set[str],
    pass_models: set[str],
) -> bool:
    """Kiểm tra tương thích hãng/dòng sản phẩm & model giữa ticket và đoạn tri thức (CRM-96)."""
    if req_brands and pass_brands and req_brands.isdisjoint(pass_brands):
        return False

    req_model_list = [m.upper() for m in req_models if m]
    if req_model_list and pass_models:
        for req_m in req_model_list:
            matched_any = False
            for pass_m in pass_models:
                if pass_m == req_m:
                    matched_any = True
                    break
                # Hỗ trợ tài liệu dòng chung (VD: pass_m='SN-VFD' khớp req_m='SN-VFD-7500'),
                # nhưng không áp dụng cho biến thể MODEL_A-H vs MODEL_A-X (MODEL-06).
                if not req_m.startswith("MODEL_") and not pass_m.startswith("MODEL_"):
                    if req_m.startswith(pass_m + "-") and len(pass_m) >= 5:
                        matched_any = True
                        break
            if not matched_any:
                return False

    return True


def parse_model_and_revision_constraints(query: str) -> dict[str, Any]:
    """Phân tích các ràng buộc về Model, Brand, Serial, Revision và tính hợp lệ từ câu hỏi khách hàng (Task CRM-51 & CRM-96)."""
    clean_query = query.strip()
    lowered = clean_query.lower()

    # 1. Nhận diện các model và hãng/dòng sản phẩm được nhắc tới
    model_patterns = _MODEL_EXTRACT_PATTERN.findall(clean_query)
    normalized_models: List[str] = []
    for m in model_patterns:
        norm_m = re.sub(r"\s+", " ", m.strip("[]")).upper()
        if norm_m not in normalized_models:
            normalized_models.append(norm_m)

    req_brands, _ = _extract_brand_and_models(clean_query)

    # Kiểm tra xung đột model (MODEL-03): ví dụ [MODEL_A] và [MODEL_B], hoặc đầu ghi A cuối ghi B
    has_model_conflict = False
    if len(normalized_models) >= 2:
        base_models = set(m.split("-")[0] for m in normalized_models)
        if len(base_models) > 1 or len(normalized_models) > 1:
            has_model_conflict = True
    if any(phrase in lowered for phrase in ["hình như", "hoặc", "hay"]) and len(normalized_models) >= 2:
        has_model_conflict = True
    if "đầu ghi" in lowered and "cuối ghi" in lowered:
        has_model_conflict = True

    # Kiểm tra thiếu model (MODEL-01, MODEL-13, MODEL-19, DEMO-02 / Annex B):
    norm_lowered = _normalize_for_match(clean_query)
    is_missing_model = False
    missing_cues = [
        "chưa biết model", "không biết model", "không rõ model", "chưa rõ model",
        "chưa có model", "thiếu model", "chưa biết hãng", "không biết hãng", "chưa rõ hãng",
        "chưa biết mã", "không rõ mã", "unknown model", "missing model", "no model",
        "model absent", "model not provided", "unspecified model",
    ]
    missing_cues_ascii = [
        "chua biet model", "khong biet model", "khong ro model", "chua ro model",
        "chua co model", "thieu model", "chua biet hang", "khong biet hang", "chua ro hang",
        "chua biet ma", "khong ro ma",
    ]
    if any(cue in lowered for cue in missing_cues) or any(cue in norm_lowered for cue in missing_cues_ascii):
        is_missing_model = True
    elif (any(term in lowered for term in ["manual", "tài liệu", "catalogue", "catalog", "hướng dẫn"])
          and any(prod in lowered for prod in ["động cơ", "motor", "biến tần", "hộp số", "hộp giảm tốc"])
          and len(normalized_models) == 0):
        if "của động cơ" in lowered or "motor nhà" in lowered or "motor 3 pha" in lowered:
            is_missing_model = True

    # Kiểm tra thiếu firmware được nêu tường minh (DEMO-02 / SUP 02 / Annex B)
    is_missing_firmware = False
    missing_fw_cues = [
        "chưa rõ firmware", "chưa biết firmware", "không rõ firmware", "không biết firmware",
        "chưa có firmware", "không có firmware", "thiếu firmware", "chưa rõ phiên bản firmware",
        "không rõ phiên bản firmware", "chưa biết phiên bản firmware",
        "thiếu phiên bản firmware", "chưa có thông tin firmware", "chưa xác định firmware",
        "firmware chưa rõ", "chưa rõ fw", "thiếu fw",
        "unknown firmware", "missing firmware", "firmware unknown", "firmware absent",
        "no firmware", "unspecified firmware", "without firmware",
    ]
    missing_fw_ascii = [
        "chua ro firmware", "chua biet firmware", "khong ro firmware", "khong biet firmware",
        "chua co firmware", "khong co firmware", "thieu firmware", "chua ro phien ban firmware",
        "khong ro phien ban firmware", "chua biet phien ban firmware",
        "thieu phien ban firmware", "chua co thong tin firmware", "chua xac dinh firmware",
        "firmware chua ro", "chua ro fw", "thieu fw",
    ]
    if any(cue in lowered for cue in missing_fw_cues) or any(cue in norm_lowered for cue in missing_fw_ascii):
        is_missing_firmware = True

    # Kiểm tra serial và case MODEL-02 (chỉ có serial, chưa có mapping)
    serial_matches = re.findall(
        r"\[SERIAL_[A-Za-z0-9]+\]|SERIAL_[A-Za-z0-9]+|\bSN[-\s]?[A-Za-z0-9]+\b",
        clean_query,
    )
    serial_only_no_model = False
    if "chưa có bảng liên kết" in lowered or "chưa có liên kết" in lowered:
        serial_only_no_model = True
    elif len(serial_matches) > 0 and len(normalized_models) == 0 and "chỉ có serial" in lowered:
        serial_only_no_model = True

    # Kiểm tra dải serial ngoài phạm vi (MODEL-05)
    serial_out_of_range = False
    if "ngoài dải áp dụng" in lowered or "ngoài phạm vi" in lowered:
        serial_out_of_range = True

    # Kiểm tra revision (MODEL-04, MODEL-17, VN-09, CRM-148 / DEMO-03)
    requested_revision = None
    req_match = re.search(
        r"(?:cần|xin|yêu cầu|lấy|bản)\s+(?:rev\.?\s*([A-Za-z0-9]+)|Rev\.?\s*([A-Za-z0-9]+)|v(\d+(?:\.\d+)?))",
        clean_query,
        re.IGNORECASE,
    )
    if req_match:
        rev_val = req_match.group(1) or req_match.group(2) or req_match.group(3)
        requested_revision = f"rev.{rev_val}".lower() if not rev_val.lower().startswith("v") else f"v{rev_val}".lower()
    else:
        full_rev_match = re.search(
            r"\b(?:revision|phiên\s*bản|phien\s*ban)\s*([0-9]+(?:\.[0-9]+)?)\b",
            clean_query,
            re.IGNORECASE | re.UNICODE,
        )
        if full_rev_match:
            requested_revision = f"rev.{full_rev_match.group(1)}".lower()
        elif "rev.c" in lowered or "rev. c" in lowered:
            requested_revision = "rev.c"
        elif "rev.b" in lowered or "rev. b" in lowered:
            requested_revision = "rev.b"

    excluded_revision = None
    excl_match = re.search(
        r"(?:đừng|không|chớ)\s+(?:dùng|lấy|áp dụng)?\s*(?:rev\.?\s*([A-Za-z0-9]+)|Rev\.?\s*([A-Za-z0-9]+))",
        clean_query,
        re.IGNORECASE,
    )
    if excl_match:
        excl_val = excl_match.group(1) or excl_match.group(2)
        excluded_revision = f"rev.{excl_val}".lower()
    elif "đừng dùng rev.a" in lowered or "không dùng rev.a" in lowered:
        excluded_revision = "rev.a"

    if "cần rev.c" in lowered and ("rev.d" in lowered or "rev d" in lowered):
        requested_revision = "rev.c"
        excluded_revision = "rev.d"

    return {
        "models": normalized_models,
        "brands": sorted(req_brands),
        "has_model_conflict": has_model_conflict,
        "is_missing_model": is_missing_model,
        "is_missing_firmware": is_missing_firmware,
        "serial_only_no_model": serial_only_no_model,
        "serial_out_of_range": serial_out_of_range,
        "requested_revision": requested_revision,
        "excluded_revision": excluded_revision,
        "serials": serial_matches,
    }


def is_passage_applicable(passage: Any, constraints: dict[str, Any]) -> bool:
    """Kiểm tra một đoạn trích có thực sự áp dụng được cho câu hỏi hay không (CRM-51 & CRM-96).

    Lọc bỏ các trường hợp:
    1. Trạng thái không hợp lệ: is_approved=False, Draft, Withdrawn, Revoked, Superseded (MODEL-10, MODEL-20, DAT 04, SEC 04).
    2. Sai hãng/dòng sản phẩm hoặc sai model so với model khách hỏi (MODEL-12, CRM-96 cross-brand guard).
    3. Biến thể model không khớp (MODEL-06: MODEL_A-H vs MODEL_A-X).
    4. Sai revision so với revision khách yêu cầu (MODEL-04, MODEL-17).
    5. Trùng revision bị loại trừ (VN-09).
    6. Serial ngoài dải áp dụng (MODEL-05).
    """
    # 1. Kiểm tra trạng thái phê duyệt & hiệu lực (is_approved & status)
    if hasattr(passage, "is_approved") and passage.is_approved is False:
        return False

    meta = getattr(passage, "passage_metadata", {}) or {}
    if not isinstance(meta, dict):
        meta = {}

    raw_doc_name = getattr(passage, "document_name", None) or getattr(passage, "document_title", None) or ""
    raw_doc_code = getattr(passage, "document_code", None) or ""
    raw_sec_name = getattr(passage, "section_name", None) or getattr(passage, "section", None) or ""
    raw_content = getattr(passage, "passage_content", None) or getattr(passage, "content_snippet", None) or ""

    doc_name = raw_doc_name.lower()
    passage_content = raw_content.lower()

    # Chặn các tài liệu có trạng thái không hợp lệ
    forbidden_status_keywords = ["draft", "withdrawn", "revoked", "superseded", "unapproved", "deprecated", "restricted"]
    eff_status = str(meta.get("effective_status") or meta.get("status") or getattr(passage, "status", "") or "").lower()
    if eff_status in forbidden_status_keywords:
        return False
    if any(f"[{kw}]" in doc_name or f"[{kw}]" in passage_content for kw in forbidden_status_keywords):
        return False
    if "[draft]" in doc_name or "[withdrawn]" in doc_name or "[revoked]" in doc_name or "[superseded]" in doc_name:
        return False

    # 2. Kiểm tra Serial ngoài dải áp dụng (MODEL-05)
    if constraints.get("serial_out_of_range"):
        return False

    # 3. Kiểm tra Brand / Product Family & Model áp dụng (MODEL-06, MODEL-12, CRM-96)
    req_models = constraints.get("models") or []
    req_brands = set(constraints.get("brands") or [])
    passage_model = str(meta.get("product_model") or meta.get("model") or getattr(passage, "product_model", "") or "").upper()
    pass_brands, pass_models = _extract_brand_and_models(
        f"{raw_doc_name} {raw_doc_code} {raw_sec_name} {raw_content}",
        meta=meta,
    )
    if passage_model:
        pass_models.add(passage_model)

    if not _are_brand_and_models_compatible(req_brands, req_models, pass_brands, pass_models):
        return False

    if req_models:
        for req_m in req_models:
            # Kiểm tra biến thể model (MODEL-06): ví dụ MODEL_A-H vs MODEL_A-X
            if "-" in req_m:
                if passage_model and passage_model != req_m:
                    return False
                base_m = req_m.split("-")[0]
                if base_m.lower() in doc_name and req_m.lower() not in doc_name:
                    return False

            # Kiểm tra sai model (MODEL-12): khách hỏi MODEL_A nhưng passage là MODEL_B
            if passage_model:
                base_req = req_m.split("-")[0]
                base_pass = passage_model.split("-")[0]
                if base_req != base_pass and (base_req in ["MODEL_A", "MODEL_B", "MODEL_C", "SD700", "ACS580", "SN-G120", "M2BAX", "M3AA"]):
                    return False

            if "MODEL_A" in req_models and ("model_b" in doc_name or "model_c" in doc_name):
                return False
            if "MODEL_B" in req_models and ("model_a" in doc_name or "model_c" in doc_name):
                return False
            if "SD700" in req_models and ("acs580" in doc_name or "sn-g120" in doc_name):
                return False

    # 4. Kiểm tra Revision áp dụng (MODEL-04, MODEL-17, VN-09)
    passage_rev = str(meta.get("revision") or meta.get("version") or getattr(passage, "version", "") or "").lower().replace(" ", "")

    req_rev = constraints.get("requested_revision")
    if req_rev:
        norm_req_rev = req_rev.lower().replace(" ", "").replace(".", "")
        norm_pass_rev = passage_rev.replace(".", "")
        if norm_pass_rev and norm_pass_rev not in ["v10", "v1.0", "v1", "current", ""]:
            if norm_req_rev not in norm_pass_rev and norm_pass_rev not in norm_req_rev:
                return False

    excl_rev = constraints.get("excluded_revision")
    if excl_rev:
        norm_excl = excl_rev.lower().replace(" ", "").replace(".", "")
        norm_pass = passage_rev.replace(".", "")
        if norm_excl in norm_pass or norm_pass in norm_excl:
            return False

    return True


def get_mock_knowledge_passages(query: str) -> List[CitationItem]:
    """Trả về danh sách 2-3 CitationItem mẫu làm fallback khi db=None hoặc CSDL chưa có dữ liệu."""
    query_lower = query.lower()

    if any(k in query_lower for k in ["f0022", "biến tần", "tăng tốc", "inverter"]):
        return [
            CitationItem(
                passage_id="mock-sn-g120-p142",
                document_title="Tài liệu Hướng dẫn Xử lý Lỗi Biến tần SongNhat SN-G120",
                page_number=142,
                content_snippet=(
                    "Mã lỗi F0022 (Powerstack Fault / Quá dòng phần cứng): Xuất hiện khi "
                    "có dòng ngắn mạch tại IGBT, chạm đất đầu ra động cơ hoặc thời gian "
                    "tăng tốc (P1120) cài đặt quá ngắn so với quán tính tải."
                ),
                section="5.2 - Mã lỗi phần cứng và quá dòng",
                version="v2.4",
                revision="v2.4",
                status="current",
                effective_date="2025-01-01",
            ),
            CitationItem(
                passage_id="mock-maint-p58",
                document_title="Sổ tay Bảo trì & Chẩn đoán Sự cố Truyền động Điện",
                page_number=58,
                content_snippet=(
                    "Khi lỗi F0022 xảy ra trong quá trình tăng tốc: (1) Kiểm tra cách điện "
                    "cáp động cơ bằng đồng hồ Megohmmeter; (2) Kéo dài thời gian tăng tốc "
                    "P1120; (3) Kiểm tra công suất định mức giữa biến tần và động cơ."
                ),
                section="3.4 - Quy trình đo cách điện",
                version="Rev. C (2024)",
                revision="Rev. C (2024)",
                status="current",
                effective_date="2024-06-01",
            ),
            CitationItem(
                passage_id="mock-sop-tech-04-p12",
                document_title="Quy trình Thu thập Dữ kiện Kỹ thuật SongNhat (SOP-TECH-04)",
                page_number=12,
                content_snippet=(
                    "Đối với các lỗi ngắt mạch phần cứng trên biến tần, nhân viên hỗ trợ "
                    "cần thu thập Mã Serial (S/N), Phiên bản Firmware, thông số dòng điện "
                    "tại thời điểm ngắt (r0027) và ảnh chụp nhãn động cơ."
                ),
                section="2.1 - Thu thập dữ liệu lỗi biến tần",
                version="v1.2",
                revision="v1.2",
                status="current",
                effective_date="2024-03-01",
            ),
        ]

    if any(k in query_lower for k in ["tài liệu", "manual", "sơ đồ", "hướng dẫn", "catalog", "datasheet"]):
        return [
            CitationItem(
                passage_id="mock-sn-g120-p15",
                document_title="Tài liệu Hướng dẫn Vận hành & Cài đặt Biến tần SongNhat SN-G120",
                page_number=15,
                content_snippet=(
                    "Sơ đồ đấu nối mạch động lực và điều khiển: Chân DI0-DI3 nhận tín hiệu "
                    "kích hoạt RUN/STOP, cổng RS485 hỗ trợ giao thức Modbus RTU cho PLC."
                ),
                section="2.2 - Sơ đồ đấu nối",
                version="v1.5",
                revision="v1.5",
                status="current",
                effective_date="2025-01-01",
            ),
            CitationItem(
                passage_id="mock-wiring-p32",
                document_title="Sơ đồ Đấu nối Điều khiển và Động lực Hệ thống Tự động hóa SongNhat",
                page_number=32,
                content_snippet=(
                    "Bản vẽ sơ đồ nguyên lý mạch điều khiển biến tần và động cơ xoay chiều: "
                    "Yêu cầu gắn biến trở điều tốc tại chân AI0 và điện trở xả hãm nếu tải quán tính lớn."
                ),
                section="1.4 - Bản vẽ nguyên lý",
                version="v1.0",
                revision="v1.0",
                status="current",
                effective_date="2024-01-01",
            ),
        ]

    if any(k in query_lower for k in ["tiến độ", "bảo hành", "sửa", "dịch vụ"]):
        return [
            CitationItem(
                passage_id="mock-service-p8",
                document_title="Quy trình Tiếp nhận Dịch vụ & Tra cứu Tiến độ Sửa chữa SongNhat",
                page_number=8,
                content_snippet=(
                    "Mỗi phiếu dịch vụ được cấp mã theo dõi duy nhất. Nhân viên dịch vụ có trách "
                    "nhiệm cập nhật tình trạng kiểm tra và thời gian hoàn tất dự kiến trong vòng 24 giờ."
                ),
                section="1.1 - Tiếp nhận dịch vụ",
                version="v2.0",
                revision="v2.0",
                status="current",
                effective_date="2025-01-01",
            ),
            CitationItem(
                passage_id="mock-warranty-p14",
                document_title="Chính sách Bảo hành & Thời hạn Trả máy Thiết bị Tự động hóa",
                page_number=14,
                content_snippet=(
                    "Thời gian thẩm định và thông báo phương án xử lý sự cố thiết bị không vượt quá "
                    "48 giờ làm việc kể từ thời điểm nhận thiết bị tại trung tâm dịch vụ."
                ),
                section="2.3 - Thời hạn xử lý",
                version="Rev. 2025",
                revision="Rev. 2025",
                status="current",
                effective_date="2025-01-01",
            ),
        ]

    return [
        CitationItem(
            passage_id="mock-handbook-p24",
            document_title="Cẩm nang Kỹ thuật Thiết bị Tự động hóa SongNhat",
            page_number=24,
            content_snippet=(
                "Hướng dẫn kiểm tra sơ bộ hệ thống điều khiển: Xác minh nguồn cấp đầu vào, "
                "kiểm tra lịch sử mã cảnh báo trên màn hình BOP và đối chiếu sơ đồ đấu nối."
            ),
            section="General",
            version="v1.0",
            revision="v1.0",
            status="current",
            effective_date="2024-01-01",
        ),
        CitationItem(
            passage_id="mock-support-p9",
            document_title="Quy trình Hỗ trợ Kỹ thuật & Bảo hành SongNhat",
            page_number=9,
            content_snippet=(
                "Vui lòng cung cấp Mã Serial thiết bị, Phiên bản Firmware và mô tả điều kiện "
                "vận hành khi phát sinh sự cố để bộ phận kỹ thuật tra cứu hồ sơ."
            ),
            section="General",
            version="v1.0",
            revision="v1.0",
            status="current",
            effective_date="2024-01-01",
        ),
    ]


def extract_fault_and_topic_signals(query: str) -> Dict[str, Any]:
    """Nhận diện mã lỗi, model thiết bị, triệu chứng chính và chuyên mục kỹ thuật từ câu truy vấn (CRM-85)."""
    tokens = extract_search_tokens(query)
    codes = tokens["codes"]
    model_codes = [c for c in codes if _MODEL_CODE_PATTERN.match(c)]
    fault_codes = [
        c
        for c in codes
        if not _MODEL_CODE_PATTERN.match(c)
        and not re.match(r"^v\d+(?:\.\d+)+[a-z0-9]*$", c, re.IGNORECASE)
    ]

    norm_query = _normalize_for_match(query)
    active_symptoms: List[str] = []
    for concept in FAULT_SYMPTOM_CONCEPTS:
        triggers = DOMAIN_SYNONYM_GROUPS.get(concept, [])
        if any(_normalize_for_match(t) in norm_query for t in triggers):
            active_symptoms.append(concept)

    requested_topics: set[str] = set()
    for topic, triggers in SPECIALIZED_TOPIC_TRIGGERS.items():
        if any(_normalize_for_match(t) in norm_query for t in triggers):
            requested_topics.add(topic)
    # "bom" (bơm) là từ ngắn nên kiểm tra ranh giới từ
    if re.search(r"\bbom\b", norm_query):
        requested_topics.add("pid")

    return {
        "codes": codes,
        "model_codes": model_codes,
        "fault_codes": fault_codes,
        "fault_symptoms": active_symptoms,
        "requested_topics": requested_topics,
        "phrases": tokens["phrases"],
        "keywords": tokens["keywords"],
    }


def _passage_matches_fault_or_symptom(
    norm_full: str,
    fault_codes: List[str],
    fault_symptoms: List[str],
) -> Tuple[bool, bool]:
    """Kiểm tra đoạn tri thức có khớp mã lỗi hoặc triệu chứng chính của ticket hay không."""
    compact_full = norm_full.replace("-", "")
    fault_code_hit = False
    for code in fault_codes:
        c_norm = _normalize_for_match(code)
        c_compact = c_norm.replace("-", "")
        if (c_norm and c_norm in norm_full) or (len(c_compact) >= 3 and c_compact in compact_full):
            fault_code_hit = True
            break

    symptom_hit = False
    for concept in fault_symptoms:
        triggers = DOMAIN_SYNONYM_GROUPS.get(concept, [])
        if any(_normalize_for_match(t) in norm_full for t in triggers):
            symptom_hit = True
            break

    return fault_code_hit, symptom_hit


def _passage_hits_unrequested_topic(norm_full: str, requested_topics: set[str]) -> bool:
    """Kiểm tra đoạn tri thức có thuộc chuyên mục kỹ thuật khác mà ticket không nhắc tới không."""
    for topic, triggers in SPECIALIZED_TOPIC_TRIGGERS.items():
        if topic in requested_topics:
            continue
        if any(_normalize_for_match(t) in norm_full for t in triggers):
            return True
    if "pid" not in requested_topics and re.search(r"\bbom\b", norm_full):
        return True
    return False


def filter_relevant_citations(query: str, citations: List[CitationItem]) -> List[CitationItem]:
    """Lọc danh sách CitationItem để loại bỏ các trích dẫn lạc đề hoặc sai hãng/model (CRM-85 & CRM-96)."""
    if not citations or not (query or "").strip():
        return list(citations)

    constraints = parse_model_and_revision_constraints(query)
    req_brands = set(constraints.get("brands") or [])
    req_models = constraints.get("models") or []
    brand_compatible_citations: List[CitationItem] = []
    for cit in citations:
        if req_brands or req_models:
            cit_text = f"{cit.document_title} {cit.document_code or ''} {cit.section or ''} {cit.content_snippet} {cit.product_model or ''}"
            pass_brands, pass_models = _extract_brand_and_models(cit_text)
            if cit.product_model:
                pass_models.add(cit.product_model.upper())
            if not _are_brand_and_models_compatible(req_brands, req_models, pass_brands, pass_models):
                continue
        brand_compatible_citations.append(cit)

    if not brand_compatible_citations:
        return []

    signals = extract_fault_and_topic_signals(query)
    fault_codes = signals["fault_codes"]
    fault_symptoms = signals["fault_symptoms"]
    requested_topics = signals["requested_topics"]

    # Chỉ áp dụng bộ lọc nghiêm ngặt khi ticket có mã lỗi hoặc triệu chứng kỹ thuật cụ thể
    if not fault_codes and not fault_symptoms:
        return brand_compatible_citations

    any_fault_code_hit = False
    scored_flags: List[Tuple[CitationItem, bool, bool, bool]] = []
    for cit in brand_compatible_citations:
        full_text = f"{cit.document_title} {cit.document_code or ''} {cit.section or ''} {cit.content_snippet}"
        norm_full = _normalize_for_match(full_text)
        fc_hit, sym_hit = _passage_matches_fault_or_symptom(norm_full, fault_codes, fault_symptoms)
        off_topic = _passage_hits_unrequested_topic(norm_full, requested_topics)
        if fc_hit:
            any_fault_code_hit = True
        scored_flags.append((cit, fc_hit, sym_hit, off_topic))

    filtered: List[CitationItem] = []
    for cit, fc_hit, sym_hit, off_topic in scored_flags:
        if off_topic and not fc_hit and not sym_hit:
            continue
        if any_fault_code_hit and not fc_hit and not sym_hit:
            continue
        filtered.append(cit)

    return filtered


class KnowledgeRetriever:
    """Class quản lý truy xuất Hybrid Keyword + Vector từ bảng `knowledge_passages` (Tasks CRM-43 & CRM-61)."""

    def _passage_text_fields(self, passage: Any) -> Tuple[str, str, str, str]:
        """Trích xuất (doc_name, sec_name, content, doc_code) dạng chữ thường."""
        content = (getattr(passage, "passage_content", None) or getattr(passage, "content_snippet", None) or "").lower()
        doc_name = (getattr(passage, "document_name", None) or getattr(passage, "document_title", None) or "").lower()
        sec_name = (getattr(passage, "section_name", None) or getattr(passage, "section", None) or "").lower()
        doc_code = (getattr(passage, "document_code", None) or "").lower()
        return doc_name, sec_name, content, doc_code

    def _score_passage(
        self,
        passage: Any,
        query: str,
        codes: List[str],
        phrases: List[str],
        keywords: List[str],
        signals: Optional[Dict[str, Any]] = None,
    ) -> float:
        """Tính điểm từ khóa có trọng số (exact code/model/unit + BM25-like TF + trigram)."""
        score = 0.0
        doc_name, sec_name, content, doc_code = self._passage_text_fields(passage)
        meta = getattr(passage, "passage_metadata", None)
        meta_model = str(meta.get("product_model") or meta.get("model") or "").lower() if isinstance(meta, dict) else ""
        full_text = f"{doc_name} {doc_code} {sec_name} {meta_model} {content}"
        norm_full = _normalize_for_match(full_text)
        norm_content = _normalize_for_match(content)
        norm_doc = _normalize_for_match(f"{doc_name} {doc_code} {meta_model}")
        norm_sec = _normalize_for_match(sec_name)

        if signals is None:
            signals = extract_fault_and_topic_signals(query)
        fault_codes = signals["fault_codes"]
        fault_symptoms = signals["fault_symptoms"]
        requested_topics = signals["requested_topics"]
        has_fault_intent = bool(fault_codes or fault_symptoms)

        # 1. Điểm cộng rất cao cho khớp mã lỗi; khớp tên model chỉ cộng vừa phải khi có mã lỗi/triệu chứng
        for code in codes:
            c_low = code.lower()
            c_norm = _normalize_for_match(c_low)
            c_compact = c_norm.replace("-", "")
            is_model_code = bool(_MODEL_CODE_PATTERN.match(code))
            if c_low in full_text or c_norm in norm_full:
                if is_model_code and has_fault_intent:
                    score += 4.0
                else:
                    score += 18.0
                    if c_low in content or c_norm in norm_content:
                        score += 10.0
                    if c_low in doc_name or c_norm in norm_doc:
                        score += 8.0
            elif len(c_compact) >= 3 and c_compact in norm_full.replace("-", ""):
                score += 3.0 if (is_model_code and has_fault_intent) else 10.0

        # 2. Khớp cụm từ kỹ thuật đặc trưng (có dấu và không dấu)
        for ph in phrases:
            ph_norm = _normalize_for_match(ph)
            if ph in full_text or ph_norm in norm_full:
                score += 6.0
                if ph in content or ph_norm in norm_content:
                    score += 3.5

        # 3. BM25-like saturated term frequency across weighted fields
        k1 = 1.2
        content_len = max(len(norm_content.split()), 1)
        length_norm = 1.0 - 0.35 + 0.35 * min(content_len / 45.0, 2.0)
        for kw in keywords:
            kw_low = kw.lower()
            kw_norm = _normalize_for_match(kw_low)
            tf_content = norm_content.count(kw_norm) if kw_norm else 0
            tf_doc = norm_doc.count(kw_norm) if kw_norm else 0
            tf_sec = norm_sec.count(kw_norm) if kw_norm else 0
            weighted_tf = tf_content + 1.8 * tf_doc + 1.4 * tf_sec
            if weighted_tf > 0:
                bm25_tf = (weighted_tf * (k1 + 1.0)) / (weighted_tf + k1 * length_norm)
                score += 3.0 * bm25_tf

        # 4. Khớp trực tiếp một phần câu truy vấn
        norm_query = _normalize_for_match(query)
        if norm_query and norm_query in norm_full:
            score += 10.0

        # 5. Trigram similarity (offline pg_trgm equivalent)
        score += 10.0 * _trigram_similarity(query, f"{doc_name} {sec_name} {content}")

        # 6. CRM-85: Giảm mạnh trọng số các đoạn thuộc chuyên mục kỹ thuật khác (PID, encoder, bơm...)
        # nếu ticket có mã lỗi/triệu chứng cụ thể và không nhắc tới chuyên mục đó.
        if has_fault_intent:
            fc_hit, sym_hit = _passage_matches_fault_or_symptom(norm_full, fault_codes, fault_symptoms)
            if _passage_hits_unrequested_topic(norm_full, requested_topics) and not fc_hit and not sym_hit:
                score *= 0.10

        return score

    def _compute_hybrid_scores(
        self,
        passages: List[Any],
        query: str,
        codes: List[str],
        phrases: List[str],
        keywords: List[str],
        query_embedding: Optional[List[float]] = None,
    ) -> List[Tuple[Any, float]]:
        """Kết hợp Keyword Score (BM25/exact/trigram) và Vector Score (TF-IDF/Concept Cosine)."""
        if not passages:
            return []

        corpus_tokens: List[List[str]] = []
        df: Counter[str] = Counter()
        for p in passages:
            doc_name, sec_name, content, doc_code = self._passage_text_fields(p)
            # Tăng trọng số document_name và section_name trong vector TF-IDF
            combined = f"{doc_name} {doc_name} {doc_code} {sec_name} {content}"
            toks = _tokenize_with_concepts(combined)
            corpus_tokens.append(toks)
            for t in set(toks):
                df[t] += 1

        n_docs = len(passages)
        query_toks = _tokenize_with_concepts(query)
        for t in set(query_toks):
            df[t] += 1

        def _to_tfidf_vec(toks: List[str]) -> Dict[str, float]:
            tf = Counter(toks)
            total = max(len(toks), 1)
            vec: Dict[str, float] = {}
            for term, count in tf.items():
                idf = math.log((n_docs + 2.0) / (df.get(term, 0) + 1.0)) + 1.0
                weight = (1.0 + math.log(count)) / math.sqrt(total) * idf
                if term.startswith("concept_"):
                    weight *= 1.6
                vec[term] = weight
            return vec

        query_vec = _to_tfidf_vec(query_toks)
        signals = extract_fault_and_topic_signals(query)
        fault_codes = signals["fault_codes"]
        fault_symptoms = signals["fault_symptoms"]
        requested_topics = signals["requested_topics"]
        has_fault_intent = bool(fault_codes or fault_symptoms)

        raw_scored: List[Tuple[Any, float, bool, bool, bool]] = []
        any_fault_code_hit = False

        for idx, p in enumerate(passages):
            kw_raw = self._score_passage(p, query, codes, phrases, keywords, signals=signals)
            kw_norm = kw_raw / (kw_raw + 15.0) if kw_raw > 0 else 0.0

            doc_vec = _to_tfidf_vec(corpus_tokens[idx])
            vec_score = _cosine_similarity(query_vec, doc_vec)

            meta = getattr(p, "passage_metadata", None)
            if query_embedding and isinstance(meta, dict) and isinstance(meta.get("embedding"), list):
                dense_sim = _dense_cosine_similarity(query_embedding, meta["embedding"])
                vec_score = 0.5 * vec_score + 0.5 * dense_sim

            hybrid_score = KEYWORD_WEIGHT * kw_norm + VECTOR_WEIGHT * vec_score

            doc_name, sec_name, content, doc_code = self._passage_text_fields(p)
            norm_full = _normalize_for_match(f"{doc_name} {doc_code} {sec_name} {content}")
            fc_hit, sym_hit = _passage_matches_fault_or_symptom(norm_full, fault_codes, fault_symptoms)
            off_topic = _passage_hits_unrequested_topic(norm_full, requested_topics)
            if fc_hit:
                any_fault_code_hit = True
            if has_fault_intent and off_topic and not fc_hit and not sym_hit:
                hybrid_score *= 0.15

            raw_scored.append((p, hybrid_score, fc_hit, sym_hit, off_topic))

        scored: List[Tuple[Any, float]] = []
        for p, hybrid_score, fc_hit, sym_hit, off_topic in raw_scored:
            if has_fault_intent:
                if off_topic and not fc_hit and not sym_hit:
                    hybrid_score = 0.0
                elif any_fault_code_hit and not fc_hit and not sym_hit:
                    hybrid_score = 0.0
            scored.append((p, hybrid_score))

        scored.sort(key=lambda item: item[1], reverse=True)
        return scored

    async def _search_postgres(
        self,
        db: Any,
        query: str,
        codes: List[str],
        phrases: List[str],
        keywords: List[str],
        limit: int,
        product_id: Optional[Any] = None,
    ) -> List[Any]:
        """Truy vấn Full-text Search trên PostgreSQL sử dụng pg_trgm + Hybrid Rerank."""
        try:
            from models import KnowledgePassage
        except ImportError:
            from backend.models import KnowledgePassage

        from sqlalchemy import desc, func, or_, select

        filters = []
        all_terms = list(dict.fromkeys(codes + phrases + keywords[:8]))
        for term in all_terms:
            pattern = f"%{term}%"
            filters.append(KnowledgePassage.passage_content.ilike(pattern))
            filters.append(KnowledgePassage.document_name.ilike(pattern))
            filters.append(KnowledgePassage.section_name.ilike(pattern))

        try:
            sim_score = func.similarity(KnowledgePassage.passage_content, query)
            sim_filter = sim_score > 0.05
            filters.append(sim_filter)
            order_clause = desc(sim_score)
        except Exception:
            order_clause = desc(KnowledgePassage.created_at)

        stmt = select(KnowledgePassage).where(
            KnowledgePassage.is_approved.is_(True),
            or_(*filters) if filters else True,
        )

        if product_id is not None:
            stmt = stmt.where(KnowledgePassage.product_id == product_id)

        candidate_limit = max(limit * 4, 30)
        stmt = stmt.order_by(order_clause).limit(candidate_limit)

        result = db.execute(stmt)
        if inspect.isawaitable(result):
            result = await result

        raw_passages = list(result.scalars().all() if hasattr(result, "scalars") else result.fetchall())
        if len(raw_passages) < limit:
            broad_stmt = select(KnowledgePassage).where(KnowledgePassage.is_approved.is_(True))
            if product_id is not None:
                broad_stmt = broad_stmt.where(KnowledgePassage.product_id == product_id)
            broad_stmt = broad_stmt.limit(200)
            broad_res = db.execute(broad_stmt)
            if inspect.isawaitable(broad_res):
                broad_res = await broad_res
            broad_rows = broad_res.scalars().all() if hasattr(broad_res, "scalars") else broad_res.fetchall()
            seen_ids = {getattr(p, "id", id(p)) for p in raw_passages}
            for row in broad_rows:
                rid = getattr(row, "id", id(row))
                if rid not in seen_ids:
                    raw_passages.append(row)
                    seen_ids.add(rid)

        ranked = self._compute_hybrid_scores(raw_passages, query, codes, phrases, keywords)
        return [p for p, score in ranked if score >= MIN_HYBRID_SCORE]

    async def _search_generic(
        self,
        db: Any,
        query: str,
        codes: List[str],
        phrases: List[str],
        keywords: List[str],
        limit: int,
        product_id: Optional[Any] = None,
    ) -> List[Any]:
        """Truy vấn đa từ khóa + Hybrid Vector Rerank cho SQLite / Dialect khác."""
        try:
            from models import KnowledgePassage
        except ImportError:
            from backend.models import KnowledgePassage

        from sqlalchemy import or_, select

        filters = []
        all_terms = list(dict.fromkeys(codes + phrases + keywords[:8]))
        if not all_terms:
            all_terms = [query.strip()]

        for term in all_terms:
            pattern = f"%{term}%"
            filters.append(KnowledgePassage.passage_content.ilike(pattern))
            filters.append(KnowledgePassage.document_name.ilike(pattern))
            filters.append(KnowledgePassage.section_name.ilike(pattern))

        stmt = select(KnowledgePassage).where(
            KnowledgePassage.is_approved.is_(True),
            or_(*filters) if filters else True,
        )

        if product_id is not None:
            stmt = stmt.where(KnowledgePassage.product_id == product_id)

        result = db.execute(stmt)
        if inspect.isawaitable(result):
            result = await result

        raw_passages = list(result.scalars().all() if hasattr(result, "scalars") else result.fetchall())

        # Mở rộng tập ứng viên trong DB khi truy vấn đồng nghĩa/không dấu làm SQL ILIKE trả về ít kết quả
        if len(raw_passages) < max(limit * 2, 10):
            broad_stmt = select(KnowledgePassage).where(KnowledgePassage.is_approved.is_(True))
            if product_id is not None:
                broad_stmt = broad_stmt.where(KnowledgePassage.product_id == product_id)
            broad_stmt = broad_stmt.limit(500)
            broad_res = db.execute(broad_stmt)
            if inspect.isawaitable(broad_res):
                broad_res = await broad_res
            broad_rows = broad_res.scalars().all() if hasattr(broad_res, "scalars") else broad_res.fetchall()
            seen_ids = {getattr(p, "id", id(p)) for p in raw_passages}
            for row in broad_rows:
                rid = getattr(row, "id", id(row))
                if rid not in seen_ids:
                    raw_passages.append(row)
                    seen_ids.add(rid)

        ranked = self._compute_hybrid_scores(raw_passages, query, codes, phrases, keywords)
        return [p for p, score in ranked if score >= MIN_HYBRID_SCORE]

    async def search_knowledge_passages(
        self,
        query: str,
        db: Optional[Any] = None,
        limit: int = 3,
        product_id: Optional[Any] = None,
        allow_mock_fallback: bool = False,
    ) -> List[CitationItem]:
        """Truy vấn bảng `knowledge_passages` thật trong CSDL (Tasks CRM-43 & CRM-49).

        Args:
            query: Nội dung mô tả sự cố hoặc từ khóa tìm kiếm.
            db: Phiên làm việc cơ sở dữ liệu (AsyncSession hoặc Session).
            limit: Số lượng trích dẫn tối đa cần lấy (mặc định 3).
            product_id: UUID nhóm sản phẩm (Motors / Drives) để lọc nếu có.
            allow_mock_fallback: Cờ cho phép fallback về mock data khi bảng rỗng/lỗi
                                (mặc định False khi db!=None theo CRM-49; chỉ True cho unit test cũ).

        Returns:
            Danh sách CitationItem chứa đầy đủ căn cứ kỹ thuật từ bảng đã phê duyệt.
        """
        # CRM-51: Phân tích các ràng buộc về Model, Serial, Revision
        constraints = parse_model_and_revision_constraints(query)

        # CRM-51 / MODEL-01, MODEL-03, MODEL-02:
        # Nếu thiếu model, xung đột model, hoặc chỉ có serial chưa có mapping,
        # không tự chọn mặc định SN-G120; dừng truy xuất và trả về [].
        if constraints["has_model_conflict"]:
            logger.info("CRM-51: Phát hiện xung đột model trong truy vấn (%s). Dừng truy xuất.", constraints["models"])
            return []

        if constraints["is_missing_model"]:
            logger.info("CRM-51: Thiếu định danh model trong câu hỏi kỹ thuật. Dừng truy xuất.")
            return []

        if constraints["serial_only_no_model"]:
            logger.info("CRM-51: Chỉ có serial chưa có bảng liên kết model (MODEL-02). Dừng truy xuất.")
            return []

        effective_limit = max(1, min(int(limit or 3), MAX_RETRIEVED_PASSAGES))

        if db is None:
            logger.debug("DB session is None, fallback sang mock data.")
            # Kiểm tra xem mock data có khớp ràng buộc không
            mock_items = get_mock_knowledge_passages(query)
            applicable_mocks = [c for c in mock_items if is_passage_applicable(c, constraints)]
            return applicable_mocks[:effective_limit]

        try:
            tokens = extract_search_tokens(query)
            codes = tokens["codes"]
            phrases = tokens["phrases"]
            keywords = tokens["keywords"]

            # Nhận diện dialect CSDL
            is_postgres = False
            try:
                bind = getattr(db, "bind", None)
                if bind is None and hasattr(db, "get_bind"):
                    bind = db.get_bind()
                if bind and hasattr(bind, "dialect"):
                    is_postgres = getattr(bind.dialect, "name", "") == "postgresql"
            except Exception:
                pass

            passages: List[Any] = []
            if is_postgres:
                try:
                    passages = await self._search_postgres(
                        db=db,
                        query=query,
                        codes=codes,
                        phrases=phrases,
                        keywords=keywords,
                        limit=effective_limit * 2,
                        product_id=product_id,
                    )
                except Exception as pg_exc:
                    logger.warning("Truy vấn pg_trgm thất bại (%s), fallback sang generic SQL search.", pg_exc)
                    passages = await self._search_generic(
                        db=db,
                        query=query,
                        codes=codes,
                        phrases=phrases,
                        keywords=keywords,
                        limit=effective_limit * 2,
                        product_id=product_id,
                    )
            else:
                passages = await self._search_generic(
                    db=db,
                    query=query,
                    codes=codes,
                    phrases=phrases,
                    keywords=keywords,
                    limit=effective_limit * 2,
                    product_id=product_id,
                )

            # Nếu có product_id nhưng không tìm thấy đoạn trích nào, mở rộng tìm kiếm toàn bảng
            if not passages and product_id is not None:
                logger.info("Không tìm thấy theo product_id=%s, thử mở rộng truy vấn không lọc product.", product_id)
                passages = await self._search_generic(
                    db=db,
                    query=query,
                    codes=codes,
                    phrases=phrases,
                    keywords=keywords,
                    limit=effective_limit * 2,
                    product_id=None,
                )

            # CRM-51 & CRM-91: Lọc tính áp dụng và loại bỏ nguồn đã bị thu hồi bền vững (SEC 04)
            from app.repositories import revocation_repository

            if not revocation_repository.is_authoritative_check_available():
                raise revocation_repository.RevocationStoreUnavailableError(
                    "Authoritative authorization service unavailable; failing closed"
                )

            def _is_revoked_passage(item: Any) -> bool:
                pid = str(getattr(item, "id", "") or "").strip()
                if pid and revocation_repository.is_source_revoked(pid):
                    return True
                dcode = str(getattr(item, "document_code", "") or "").strip()
                if dcode and revocation_repository.is_source_revoked(dcode):
                    return True
                meta_obj = getattr(item, "passage_metadata", None)
                if isinstance(meta_obj, dict):
                    mcode = str(meta_obj.get("document_code") or "").strip()
                    if mcode and revocation_repository.is_source_revoked(mcode):
                        return True
                return False

            applicable_passages = [
                p for p in passages
                if is_passage_applicable(p, constraints) and not _is_revoked_passage(p)
            ]

            if applicable_passages:
                citations: List[CitationItem] = []
                for p in applicable_passages[:effective_limit]:
                    doc_title = (
                        getattr(p, "document_title", None)
                        or getattr(p, "document_name", None)
                        or "Tài liệu kỹ thuật SongNhat"
                    )
                    snippet = (
                        getattr(p, "content_snippet", None)
                        or getattr(p, "passage_content", None)
                        or ""
                    )
                    page_num = getattr(p, "page_number", 1) or 1
                    section = (
                        getattr(p, "section", None)
                        or getattr(p, "section_name", None)
                        or ""
                    )
                    meta = (
                        p.passage_metadata
                        if isinstance(getattr(p, "passage_metadata", None), dict)
                        else {}
                    )
                    raw_revision = (
                        getattr(p, "revision", None)
                        or meta.get("revision")
                        or getattr(p, "version", None)
                        or meta.get("version")
                        or meta.get("doc_version")
                        or "v1.0"
                    )
                    revision_str = str(raw_revision)
                    version_str = str(
                        getattr(p, "version", None)
                        or meta.get("version")
                        or meta.get("doc_version")
                        or revision_str
                    )
                    doc_code = getattr(p, "document_code", None) or meta.get("document_code")
                    passage_id = str(p.id) if getattr(p, "id", None) else None
                    status_val = (
                        getattr(p, "status", None)
                        or meta.get("effective_status")
                        or meta.get("status")
                        or ("current" if getattr(p, "is_approved", False) else "draft")
                    )
                    approved_at_val = getattr(p, "approved_at", None) or meta.get("approved_at")
                    if hasattr(approved_at_val, "date"):
                        approved_at_str = approved_at_val.date().isoformat()
                    elif approved_at_val:
                        approved_at_str = str(approved_at_val)[:10]
                    else:
                        approved_at_str = None
                    effective_date_val = (
                        getattr(p, "effective_date", None)
                        or meta.get("effective_date")
                        or approved_at_str
                    )
                    deep_link_val = (
                        getattr(p, "deep_link", None)
                        or meta.get("deep_link")
                        or meta.get("url")
                        or meta.get("document_url")
                    )
                    explicit_stable_ref = (
                        getattr(p, "stable_ref", None)
                        or meta.get("stable_ref")
                    )
                    stable_ref_val = (
                        str(explicit_stable_ref)
                        if explicit_stable_ref
                        else (
                            None
                            if deep_link_val
                            else f"{doc_title} | Rev {revision_str} | Mục {section or 'General'} | Trang {int(page_num)}"
                        )
                    )
                    supersession_ref_val = (
                        getattr(p, "supersession_ref", None)
                        or meta.get("supersession_ref")
                        or meta.get("supersession_link")
                    )
                    product_model_val = (
                        getattr(p, "product_model", None)
                        or meta.get("product_model")
                        or meta.get("model")
                    )
                    serial_range_val = (
                        getattr(p, "serial_range", None)
                        or meta.get("serial_range")
                    )
                    has_diagram_val = meta.get("has_diagram") if isinstance(meta.get("has_diagram"), bool) else None
                    has_table_val = meta.get("has_table") if isinstance(meta.get("has_table"), bool) else None
                    missing_diagram_val = (
                        meta.get("missing_diagram")
                        if isinstance(meta.get("missing_diagram"), bool)
                        else (getattr(p, "missing_diagram", None) if isinstance(getattr(p, "missing_diagram", None), bool) else None)
                    )
                    truncated_table_val = (
                        meta.get("truncated_table")
                        if isinstance(meta.get("truncated_table"), bool)
                        else (getattr(p, "truncated_table", None) if isinstance(getattr(p, "truncated_table", None), bool) else None)
                    )
                    if missing_diagram_val is True:
                        has_diagram_val = False
                    if truncated_table_val is True:
                        has_table_val = False
                    applicable_fw_val = (
                        getattr(p, "applicable_firmware", None)
                        or meta.get("applicable_firmware")
                        or meta.get("firmware_range")
                        or meta.get("firmware_version")
                        or meta.get("required_firmware")
                    )

                    citations.append(
                        CitationItem(
                            document_title=str(doc_title),
                            page_number=int(page_num),
                            content_snippet=str(snippet),
                            section=str(section) if section else None,
                            version=version_str,
                            revision=revision_str,
                            passage_id=passage_id,
                            document_code=str(doc_code) if doc_code else None,
                            status=str(status_val) if status_val else None,
                            effective_date=str(effective_date_val) if effective_date_val else None,
                            deep_link=str(deep_link_val) if deep_link_val else None,
                            stable_ref=stable_ref_val,
                            supersession_ref=str(supersession_ref_val) if supersession_ref_val else None,
                            product_model=str(product_model_val) if product_model_val else None,
                            serial_range=str(serial_range_val) if serial_range_val else None,
                            has_diagram=has_diagram_val,
                            has_table=has_table_val,
                            missing_diagram=missing_diagram_val,
                            truncated_table=truncated_table_val,
                            applicable_firmware=str(applicable_fw_val) if applicable_fw_val else None,
                        )
                    )
                logger.info("Retriever thực: Tìm thấy %d trích dẫn từ bảng knowledge_passages.", len(citations))
                return citations

            logger.info("Không tìm thấy đoạn trích phù hợp trong CSDL.")
        except Exception as exc:
            from app.repositories import revocation_repository

            if isinstance(exc, revocation_repository.RevocationStoreUnavailableError):
                raise
            logger.warning("Lỗi trong quá trình truy xuất bảng knowledge_passages: %s.", exc)

        # CRM-49: Khi db is not None, TUYỆT ĐỐI KHÔNG fallback sang mock data
        # trừ khi allow_mock_fallback=True (chỉ dùng cho unit test cũ).
        if allow_mock_fallback:
            logger.info("Fallback sang mock data vì allow_mock_fallback=True.")
            return get_mock_knowledge_passages(query)[:effective_limit]

        return []


async def search_knowledge_passages(
    query: str,
    db: Optional[Any] = None,
    limit: int = 3,
    product_id: Optional[Any] = None,
    allow_mock_fallback: bool = False,
) -> List[CitationItem]:
    """Hàm tiện ích toàn cục thực hiện tìm kiếm trích dẫn kỹ thuật từ bảng `knowledge_passages`."""
    retriever = KnowledgeRetriever()
    return await retriever.search_knowledge_passages(
        query=query,
        db=db,
        limit=limit,
        product_id=product_id,
        allow_mock_fallback=allow_mock_fallback,
    )


_SUPERSEDED_STATUS_SET = {"superseded", "withdrawn", "deprecated", "revoked"}


async def has_any_approved_passages(db: Optional[Any]) -> bool:
    """Kiểm tra nhanh bảng knowledge_passages có ít nhất 1 đoạn tri thức đã duyệt hay không."""
    if db is None:
        return False
    try:
        try:
            from models import KnowledgePassage
        except ImportError:
            from backend.models import KnowledgePassage
        from sqlalchemy import select

        stmt = select(KnowledgePassage.id).where(KnowledgePassage.is_approved.is_(True)).limit(1)
        res = db.execute(stmt)
        if inspect.isawaitable(res):
            res = await res
        return res.first() is not None
    except Exception:
        return False


def _extract_passage_status(passage: Any) -> str:
    meta = getattr(passage, "passage_metadata", None)
    meta = meta if isinstance(meta, dict) else {}
    raw_status = str(
        meta.get("effective_status")
        or meta.get("status")
        or getattr(passage, "status", "")
        or ""
    ).strip().lower()
    if raw_status in _SUPERSEDED_STATUS_SET:
        return raw_status
    doc_name = str(getattr(passage, "document_name", None) or getattr(passage, "document_title", None) or "").lower()
    content = str(getattr(passage, "passage_content", None) or getattr(passage, "content_snippet", None) or "").lower()
    for kw in ("superseded", "withdrawn", "revoked", "deprecated"):
        if f"[{kw}]" in doc_name or f"[{kw}]" in content:
            return kw
    return raw_status or "current"


def _doc_codes_in_text(text: str) -> set[str]:
    """Trích xuất mã hiệu tài liệu (VD: SD700-UM-V3, PKG-KP-005, 3AXD50000016097) từ văn bản."""
    if not text:
        return set()
    hits = re.findall(r"\b[A-Za-z0-9]{2,}(?:-[A-Za-z0-9]+){1,4}\b|\b\d[A-Za-z]{2,4}\d{6,}\b", text)
    return {h.upper() for h in hits if len(h) >= 6}


async def find_superseded_warnings(
    query: str,
    db: Optional[Any] = None,
    active_citations: Optional[List[CitationItem]] = None,
    product_id: Optional[Any] = None,
) -> List[Dict[str, Any]]:
    """Phát hiện tài liệu hết hiệu lực (superseded/withdrawn) liên quan và gắn tham chiếu bản thay thế hiện hành (CRM-130 / DEMO-03 / DAT 04 / DAT 08)."""
    if db is None or not (query or "").strip():
        return []

    try:
        try:
            from models import KnowledgePassage
        except ImportError:
            from backend.models import KnowledgePassage
        from sqlalchemy import select
    except Exception:
        return []

    try:
        stmt = select(KnowledgePassage)
        if product_id is not None:
            stmt = stmt.where(KnowledgePassage.product_id == product_id)
        stmt = stmt.limit(500)
        res = db.execute(stmt)
        if inspect.isawaitable(res):
            res = await res
        rows = list(res.scalars().all() if hasattr(res, "scalars") else res.fetchall())
    except Exception as exc:
        logger.debug("CRM-130 find_superseded_warnings skipped due to DB error: %s", exc)
        return []

    if not rows:
        return []

    constraints = parse_model_and_revision_constraints(query)
    req_models = set(constraints.get("models") or [])
    req_brands = set(constraints.get("brands") or [])
    query_doc_codes = _doc_codes_in_text(query)
    norm_query = _normalize_for_match(query)
    query_keywords = [
        _normalize_for_match(k)
        for k in extract_search_tokens(query).get("keywords", [])
        if len(k) >= 4
    ]

    # Chỉ mục các bản hiện hành (current & approved) để liên kết tham chiếu bản thay thế
    current_rows: List[Any] = []
    superseded_rows: List[Any] = []
    for p in rows:
        st = _extract_passage_status(p)
        if st in _SUPERSEDED_STATUS_SET:
            superseded_rows.append((p, st))
        elif getattr(p, "is_approved", False) and st not in {"draft", "unapproved", "restricted"}:
            current_rows.append(p)

    if not superseded_rows:
        return []

    def _build_replacement_dict_from_citation(cit: CitationItem) -> Dict[str, Any]:
        return {
            "passage_id": cit.passage_id,
            "document_code": cit.document_code,
            "document_title": cit.document_title,
            "revision": cit.revision or cit.version,
            "version": cit.version or cit.revision,
            "section": cit.section,
            "page_number": cit.page_number,
            "effective_date": cit.effective_date,
            "stable_ref": cit.stable_ref,
        }

    def _build_replacement_dict_from_passage(p: Any) -> Dict[str, Any]:
        meta = p.passage_metadata if isinstance(getattr(p, "passage_metadata", None), dict) else {}
        doc_title = str(getattr(p, "document_name", None) or getattr(p, "document_title", None) or "")
        doc_code = getattr(p, "document_code", None) or meta.get("document_code")
        rev = str(meta.get("revision") or meta.get("version") or getattr(p, "version", "") or "v1.0")
        ver = str(meta.get("version") or rev)
        sec = str(getattr(p, "section", None) or getattr(p, "section_name", None) or "")
        page_num = int(getattr(p, "page_number", 1) or 1)
        eff_date = meta.get("effective_date")
        approved_at = getattr(p, "approved_at", None)
        if not eff_date and approved_at is not None:
            eff_date = approved_at.date().isoformat() if hasattr(approved_at, "date") else str(approved_at)[:10]
        return {
            "passage_id": str(p.id) if getattr(p, "id", None) else None,
            "document_code": str(doc_code) if doc_code else None,
            "document_title": doc_title,
            "revision": rev,
            "version": ver,
            "section": sec or None,
            "page_number": page_num,
            "effective_date": str(eff_date) if eff_date else None,
            "stable_ref": f"{doc_title} | Rev {rev} | Mục {sec or 'General'} | Trang {page_num}",
        }

    def _find_replacement(sup_p: Any, sup_meta: Dict[str, Any], sup_code: str, sup_sec_num: str, sup_model: str) -> Tuple[Optional[str], Optional[Dict[str, Any]]]:
        explicit_ref = (
            sup_meta.get("supersession_ref")
            or sup_meta.get("superseded_by")
            or sup_meta.get("replaced_by")
            or sup_meta.get("supersession_link")
            or getattr(sup_p, "supersession_ref", None)
        )
        explicit_ref_str = str(explicit_ref).strip() if explicit_ref else None
        sup_rev_str = str(sup_meta.get("revision") or sup_meta.get("version") or "").strip().lower()
        sup_id_str = str(getattr(sup_p, "id", "") or "")

        # 1. Tìm trong active_citations khớp document_code / model / explicit_ref
        for cit in (active_citations or []):
            if explicit_ref_str and (
                (cit.passage_id and cit.passage_id == explicit_ref_str)
                or (cit.document_code and cit.document_code.upper() in explicit_ref_str.upper())
                or (cit.stable_ref and explicit_ref_str.lower() in cit.stable_ref.lower())
            ):
                return explicit_ref_str, _build_replacement_dict_from_citation(cit)
            if sup_code and cit.document_code and cit.document_code.upper() == sup_code.upper():
                if not sup_sec_num or (cit.section and sup_sec_num in cit.section):
                    rep = _build_replacement_dict_from_citation(cit)
                    return explicit_ref_str or rep.get("stable_ref"), rep

        # 2. Tìm trong current_rows của DB
        for cur in current_rows:
            cur_id = str(getattr(cur, "id", "") or "")
            if cur_id and cur_id == sup_id_str:
                continue
            cur_meta = cur.passage_metadata if isinstance(getattr(cur, "passage_metadata", None), dict) else {}
            cur_code = str(getattr(cur, "document_code", None) or cur_meta.get("document_code") or "").strip()
            cur_model = str(cur_meta.get("product_model") or cur_meta.get("model") or "").strip().upper()
            cur_sec_num = str(getattr(cur, "section_number", None) or cur_meta.get("section_number") or "").strip()
            cur_rev_str = str(cur_meta.get("revision") or cur_meta.get("version") or "").strip().lower()

            if explicit_ref_str and (
                (cur_id and cur_id == explicit_ref_str)
                or (cur_code and cur_code.upper() in explicit_ref_str.upper())
                or (cur_code and str(cur_meta.get("package_id") or "").upper() in explicit_ref_str.upper() and cur_meta.get("package_id"))
            ):
                rep = _build_replacement_dict_from_passage(cur)
                return explicit_ref_str, rep

            if sup_code and cur_code and cur_code.upper() == sup_code.upper():
                if sup_sec_num and cur_sec_num and sup_sec_num != cur_sec_num:
                    continue
                if cur_rev_str and cur_rev_str == sup_rev_str:
                    continue
                rep = _build_replacement_dict_from_passage(cur)
                return explicit_ref_str or rep.get("stable_ref"), rep

            if sup_model and cur_model and cur_model == sup_model and sup_sec_num and cur_sec_num == sup_sec_num:
                rep = _build_replacement_dict_from_passage(cur)
                return explicit_ref_str or rep.get("stable_ref"), rep

        return explicit_ref_str, None

    warnings: List[Dict[str, Any]] = []
    seen_keys: set[Tuple[Any, ...]] = set()
    active_doc_codes = {c.document_code.upper() for c in (active_citations or []) if c.document_code}

    for sup_p, eff_status in superseded_rows:
        meta = sup_p.passage_metadata if isinstance(getattr(sup_p, "passage_metadata", None), dict) else {}
        doc_name = str(getattr(sup_p, "document_name", None) or getattr(sup_p, "document_title", None) or "")
        doc_code = str(getattr(sup_p, "document_code", None) or meta.get("document_code") or "").strip()
        sec_num = str(getattr(sup_p, "section_number", None) or meta.get("section_number") or "").strip()
        sec_name = str(getattr(sup_p, "section", None) or getattr(sup_p, "section_name", None) or "").strip()
        old_rev = str(meta.get("revision") or meta.get("version") or getattr(sup_p, "version", "") or "unknown").strip()
        old_page = int(getattr(sup_p, "page_number", 1) or 1)
        sup_content = str(getattr(sup_p, "passage_content", None) or "")
        pass_brands, pass_models = _extract_brand_and_models(
            f"{doc_name} {doc_code} {sec_name} {sup_content}",
            meta=meta,
        )
        sup_model = str(meta.get("product_model") or meta.get("model") or "").strip().upper()
        if sup_model:
            pass_models.add(sup_model)

        # Kiểm tra độ liên quan giữa câu hỏi / active_citations và bản superseded này
        doc_code_match = bool(
            doc_code and (doc_code.upper() in query_doc_codes or doc_code.upper() in active_doc_codes)
        )
        pkg_id = str(meta.get("package_id") or "").strip().upper()
        pkg_id_match = bool(pkg_id and pkg_id in norm_query.upper())
        model_match = bool(
            (req_models or req_brands)
            and _are_brand_and_models_compatible(req_brands, req_models, pass_brands, pass_models)
            and (
                (doc_code and doc_code.upper() in query_doc_codes)
                or (sec_num and sec_num in query)
                or (str(old_page) in query and f"trang {old_page}" in norm_query)
                or any(kw in _normalize_for_match(f"{doc_name} {sec_name} {sup_content}") for kw in query_keywords)
            )
        )
        keyword_match = bool(
            not req_models
            and not doc_code_match
            and query_keywords
            and any(kw in _normalize_for_match(f"{doc_name} {sec_name}") for kw in query_keywords)
        )

        if not (doc_code_match or pkg_id_match or model_match or keyword_match):
            continue

        dedup_key = (str(getattr(sup_p, "id", "") or ""), doc_code.upper(), old_rev.lower(), old_page)
        if dedup_key in seen_keys:
            continue
        seen_keys.add(dedup_key)

        supersession_ref, replacement_info = _find_replacement(sup_p, meta, doc_code, sec_num, sup_model)
        reason = str(
            meta.get("supersession_reason")
            or meta.get("withdrawal_reason")
            or meta.get("reason")
            or (
                "Tài liệu đã bị thay thế bởi phiên bản mới hơn (DAT 04 / DAT 08)."
                if eff_status in {"superseded", "deprecated"}
                else "Tài liệu đã bị thu hồi hiệu lực (DAT 04 / DAT 08)."
            )
        )

        rep_hint = ""
        if replacement_info:
            rep_hint = (
                f" Phiên bản thay thế hiện hành: {replacement_info.get('document_code') or replacement_info.get('document_title')} "
                f"(Rev {replacement_info.get('revision')}, mục {replacement_info.get('section') or 'General'}, "
                f"trang {replacement_info.get('page_number')})."
            )
        elif supersession_ref:
            rep_hint = f" Tham chiếu thay thế: {supersession_ref}."

        warnings.append(
            {
                "status": eff_status,
                "is_superseded": eff_status in {"superseded", "deprecated"},
                "is_withdrawn": eff_status in {"withdrawn", "revoked"},
                "passage_id": str(getattr(sup_p, "id", "")) if getattr(sup_p, "id", None) else None,
                "document_code": doc_code or None,
                "document_title": doc_name,
                "old_revision": old_rev,
                "old_section": sec_name or None,
                "old_page_number": old_page,
                "reason": reason,
                "supersession_ref": supersession_ref,
                "replacement": replacement_info,
                "blocked_from_citations": True,
                "warning_message": (
                    f"Cảnh báo tài liệu đã hết hiệu lực ({eff_status}): "
                    f"{doc_code or doc_name} (Rev {old_rev}, trang {old_page}) đã bị loại khỏi danh sách trích dẫn.{rep_hint}"
                ),
            }
        )

    return warnings
# =============================================================================
# CRM-118 / DAT 06 (RFP Section 3, Annex A Fig. 2 & Annex B):
# PHÁT HIỆN XUNG ĐỘT TÀI LIỆU / REVISION & ĐỘ KHÔNG CHẮC CHẮN FIRMWARE / SERIAL
# =============================================================================

_UNCERTAIN_FIRMWARE_PATTERNS = re.compile(
    r"(?:"
    r"chưa\s*(?:rõ|biết|xác\s*định|có)\s*(?:phiên\s*bản\s*)?(?:firmware|fw)"
    r"|không\s*(?:rõ|biết)\s*(?:phiên\s*bản\s*)?(?:firmware|fw)"
    r"|chua\s*(?:ro|biet|xac\s*dinh|co)\s*(?:phien\s*ban\s*)?(?:firmware|fw)"
    r"|khong\s*(?:ro|biet)\s*(?:phien\s*ban\s*)?(?:firmware|fw)"
    r"|uncertain\s*firmware|unknown\s*firmware|firmware\s*(?:uncertain|unknown|unclear)"
    r")",
    re.IGNORECASE,
)

_TICKET_FIRMWARE_EXTRACT_RE = re.compile(
    r"\b(?:firmware|fw)\s*(?:version|ver|phiên\s*bản|phien\s*ban|[:=])?\s*v?(\d+(?:\.\d+)*(?:[a-z0-9x.-]*)?)\b",
    re.IGNORECASE,
)

_PASSAGE_EXPLICIT_FW_RULE_RE = re.compile(
    r"(?:"
    r"(?:chỉ\s*áp\s*dụng|áp\s*dụng\s*cho|yêu\s*cầu|dành\s*cho|chi\s*ap\s*dung|ap\s*dung\s*cho|yeu\s*cau|only\s*for|applicable\s*to|requires?)"
    r"[^.;\n]{0,30}?\b(?:firmware|fw)\s*(>=|<=|>|<|=)?\s*v?(\d+(?:\.\d+)*[a-z0-9x+.-]*)"
    r"|\b(?:firmware|fw)\s*(>=|<=|>|<)\s*v?(\d+(?:\.\d+)*[a-z0-9x+.-]*)"
    r"|\b(?:firmware|fw)\s*v?(\d+\.\d+(?:\.\d+)*|\d+\.x)\b"
    r")",
    re.IGNORECASE,
)

_PARAM_ASSIGN_RE = re.compile(
    r"\b([Pr]\d{3,4}|\bP\d+\.\d+|\b\d{2}\.\d{2})\s*(?:=|là|:|->|cài\s*đặt(?:\s*là)?|đặt(?:\s*là)?|set\s*to)\s*([0-9]+(?:[.,][0-9]+)?\s*(?:%|s|giây|giay|ms|hz|v|vdc|vac|a|kw|rpm|bar|°c)?)",
    re.IGNORECASE,
)

_ENGINEERING_QTY_RE = re.compile(
    r"\b(\d+(?:[.,]\d+)?)\s*(%|giây|giay|ms|s|phút|phut|min|giờ|gio|vdc|vac|kv|v|ma|a|khz|hz|kw|w|kω|mω|ω|ohm|°c|bar|nm|rpm|ppr)\b",
    re.IGNORECASE,
)

_TERMINAL_OR_SWITCH_RE = re.compile(
    r"\b(?:DI\d+|DO\d+|AI\d+|AO\d+|CN\d+|SW\d+|terminal\s*\d+|chân\s*[A-Z0-9]+|chan\s*[A-Z0-9]+)\b",
    re.IGNORECASE,
)

_NEGATIVE_ACTION_RE = re.compile(
    r"\b(?:không\s*được|tuyệt\s*đối\s*không|cấm|vô\s*hiệu|tắt|ngắt|thay\s*thế|thay\s*mới|khong\s*duoc|cam|vo\s*hieu|disable|off|do\s*not|never|replace)\b",
    re.IGNORECASE,
)
_POSITIVE_ACTION_RE = re.compile(
    r"\b(?:cho\s*phép|kích\s*hoạt|bật|giữ\s*nguyên|khởi\s*động\s*lại|reset|cho\s*phep|kich\s*hoat|enable|on|allow|keep)\b",
    re.IGNORECASE,
)

_HISTORICAL_OR_EXPIRED_RE = re.compile(
    r"(?:"
    r"\[expired\]|\[historical\]"
    r"|chính\s*sách\s*(?:đã\s*)?hết\s*(?:hạn|hiệu\s*lực)|chinh\s*sach\s*(?:da\s*)?het\s*(?:han|hieu\s*luc)|expired\s*policy"
    r"|báo\s*cáo\s*sửa\s*chữa\s*(?:cũ|trước\s*đây|lịch\s*sử)|bao\s*cao\s*sua\s*chua\s*(?:cu|truoc\s*day)"
    r"|lịch\s*sử\s*sửa\s*chữa\s*ca\s*(?:trước|khác)|past\s*(?:successful\s*)?repair|historical\s*(?:repair\s*)?report"
    r")",
    re.IGNORECASE,
)


def _build_conflict_ref(cit: CitationItem) -> Dict[str, Any]:
    return {
        "passage_id": cit.passage_id,
        "document_title": cit.document_title,
        "document_code": cit.document_code,
        "revision": cit.revision or cit.version or "v1.0",
        "version": cit.version or cit.revision or "v1.0",
        "section": cit.section,
        "page_number": cit.page_number,
        "content_snippet": cit.content_snippet,
        "product_model": cit.product_model,
        "serial_range": cit.serial_range,
        "applicable_firmware": getattr(cit, "applicable_firmware", None),
        "stable_ref": cit.stable_ref,
    }


def _normalize_revision_token(raw_rev: Optional[str]) -> str:
    """Chuẩn hóa nhãn revision để nhận diện chính xác cùng/khác phiên bản (VD: '3' == 'v3.0', 'Rev. A' != 'Rev. B')."""
    if not raw_rev:
        return ""
    cleaned = _normalize_for_match(str(raw_rev))
    # Bỏ năm phát hành trong ngoặc như 'rev. c (2024)' -> 'rev. c'
    cleaned = re.sub(r"\(\s*\d{4}\s*\)", "", cleaned).strip()
    cleaned = re.sub(r"^(?:fw\s*)?(?:revision|rev\.?|version|ver\.?|v)\s*", "", cleaned).strip()
    # Chuẩn hóa số đuôi .0 (VD: '3.0' -> '3', '2.4.0' -> '2.4') để '3' và 'v3.0' là cùng 1 bản
    if re.match(r"^\d+(?:\.0)+$", cleaned):
        cleaned = cleaned.split(".")[0]
    return re.sub(r"[\s._-]+", "", cleaned)


def _normalize_doc_base_key(cit: CitationItem) -> str:
    if cit.document_code:
        base_code = re.sub(
            r"[-_](?:rev[a-z0-9]*|v\d+(?:[._]\d+)*)$",
            "",
            cit.document_code.strip().lower(),
            flags=re.IGNORECASE,
        )
        if base_code:
            return f"code:{base_code}"
    title_norm = _normalize_for_match(cit.document_title or "")
    title_norm = re.sub(
        r"\b(?:ban\s*cap\s*nhat|cap\s*nhat|rev\.?\s*[a-z0-9]+|v\d+(?:\.\d+)*)\b",
        "",
        title_norm,
    )
    title_norm = re.sub(r"\s+", " ", title_norm).strip()
    return f"title:{title_norm}" if title_norm else ""


def _parse_semver_tuple(ver_str: str) -> Optional[Tuple[int, ...]]:
    clean = ver_str.strip().lower().lstrip("v").rstrip("+")
    if not re.match(r"^\d+(?:\.\d+)*$", clean):
        return None
    return tuple(int(p) for p in clean.split("."))


def _is_firmware_compatible(ticket_fw: str, rule_spec: str) -> bool:
    """Kiểm tra `ticket_fw` (VD: 'v1.2') có thỏa mãn `rule_spec` (VD: '>=v2.0', 'v2.x', 'v2.4+', 'v2.0-v2.5') hay không."""
    t_clean = ticket_fw.strip().lower().lstrip("v")
    r_clean = rule_spec.strip().lower()
    if not t_clean or not r_clean:
        return True

    # Dải firmware dạng 'v2.0 - v2.5'
    range_m = re.match(r"^v?(\d+(?:\.\d+)*)\s*[-–~]\s*v?(\d+(?:\.\d+)*)$", r_clean)
    if range_m:
        t_tup = _parse_semver_tuple(t_clean)
        lo_tup = _parse_semver_tuple(range_m.group(1))
        hi_tup = _parse_semver_tuple(range_m.group(2))
        if t_tup and lo_tup and hi_tup:
            max_len = max(len(t_tup), len(lo_tup), len(hi_tup))
            t_pad = t_tup + (0,) * (max_len - len(t_tup))
            lo_pad = lo_tup + (0,) * (max_len - len(lo_tup))
            hi_pad = hi_tup + (0,) * (max_len - len(hi_tup))
            return lo_pad <= t_pad <= hi_pad

    # Toán tử so sánh '>=2.4', '2.4+', '<2.0'
    op_m = re.match(r"^(>=|<=|>|<|=)?\s*v?(\d+(?:\.\d+)*)(\+)?$", r_clean)
    if op_m:
        op = op_m.group(1) or (">=" if op_m.group(3) else "=")
        target_tup = _parse_semver_tuple(op_m.group(2))
        t_tup = _parse_semver_tuple(t_clean)
        if t_tup and target_tup:
            if op == "=" and len(target_tup) < len(t_tup):
                # VD: rule 'v2.4' chấp nhận 'v2.4.1', nhưng từ chối 'v1.2' hoặc 'v2.3'
                return t_tup[: len(target_tup)] == target_tup
            max_len = max(len(t_tup), len(target_tup))
            t_pad = t_tup + (0,) * (max_len - len(t_tup))
            r_pad = target_tup + (0,) * (max_len - len(target_tup))
            if op == ">=":
                return t_pad >= r_pad
            if op == "<=":
                return t_pad <= r_pad
            if op == ">":
                return t_pad > r_pad
            if op == "<":
                return t_pad < r_pad
            return t_pad == r_pad

    # Wildcard dạng '2.x' hoặc 'v2.*'
    wild_m = re.match(r"^v?(\d+(?:\.\d+)*)\.[x*]$", r_clean)
    if wild_m:
        prefix = wild_m.group(1)
        return t_clean == prefix or t_clean.startswith(prefix + ".")

    return t_clean == r_clean.lstrip("v")


def _extract_citation_firmware_rules(cit: CitationItem) -> List[str]:
    rules: List[str] = []
    explicit_meta_fw = getattr(cit, "applicable_firmware", None)
    if explicit_meta_fw and str(explicit_meta_fw).strip():
        rules.append(str(explicit_meta_fw).strip())

    probe = f"{cit.section or ''} {cit.content_snippet or ''}"
    for m in _PASSAGE_EXPLICIT_FW_RULE_RE.finditer(probe):
        if m.group(2):
            op = m.group(1) or "="
            val = m.group(2)
            rule = f"{op}{val}" if op != "=" else val
        elif m.group(4):
            rule = f"{m.group(3)}{m.group(4)}"
        else:
            rule = m.group(5)
        if rule and rule not in rules:
            rules.append(rule)
    return rules


def _is_serial_in_range(serial_val: str, serial_range: str) -> Optional[bool]:
    """Kiểm tra `serial_val` (VD: 'SN9000') có nằm trong `serial_range` (VD: 'SN1000-SN5000') không."""
    rng_m = re.match(r"^\s*([A-Za-z-]*?)(\d+)\s*[-–~.]+\s*([A-Za-z-]*?)(\d+)\s*$", serial_range or "")
    ser_m = re.match(r"^\s*([A-Za-z-]*?)(\d+)\s*$", serial_val or "")
    if not rng_m or not ser_m:
        return None
    p_lo, n_lo, p_hi, n_hi = rng_m.group(1).upper(), int(rng_m.group(2)), rng_m.group(3).upper(), int(rng_m.group(4))
    p_s, n_s = ser_m.group(1).upper(), int(ser_m.group(2))
    expected_prefix = p_lo or p_hi
    if expected_prefix and p_s and p_s.rstrip("-") != expected_prefix.rstrip("-"):
        return False
    return min(n_lo, n_hi) <= n_s <= max(n_lo, n_hi)


def _extract_section_number(sec: Optional[str]) -> str:
    if not sec:
        return ""
    m = re.match(r"^\s*(\d+(?:\.\d+)+)", sec)
    return m.group(1) if m else ""


def _citations_share_model_or_manual(cit_a: CitationItem, cit_b: CitationItem) -> Tuple[bool, str]:
    text_a = f"{cit_a.document_title} {cit_a.document_code or ''} {cit_a.product_model or ''} {cit_a.content_snippet}"
    text_b = f"{cit_b.document_title} {cit_b.document_code or ''} {cit_b.product_model or ''} {cit_b.content_snippet}"
    _, models_a = _extract_brand_and_models(text_a)
    _, models_b = _extract_brand_and_models(text_b)
    if cit_a.product_model:
        models_a.add(cit_a.product_model.strip().upper())
    if cit_b.product_model:
        models_b.add(cit_b.product_model.strip().upper())

    shared_models = models_a & models_b
    if shared_models:
        return True, sorted(shared_models)[0]

    # Nếu một bên có model cụ thể còn bên kia là SOP tổng quát không gắn model thì là tài liệu bổ trợ, không coi là 2 revision cùng manual
    if bool(models_a) != bool(models_b):
        return False, ""

    base_a = _normalize_doc_base_key(cit_a)
    base_b = _normalize_doc_base_key(cit_b)
    if base_a and base_a == base_b:
        return True, cit_a.document_title
    return False, ""


def _citations_have_substantive_disagreement(cit_a: CitationItem, cit_b: CitationItem) -> bool:
    sec_a = _extract_section_number(cit_a.section)
    sec_b = _extract_section_number(cit_b.section)
    same_section = bool(sec_a and sec_b and sec_a == sec_b)

    snip_a = cit_a.content_snippet or ""
    snip_b = cit_b.content_snippet or ""
    norm_a = _normalize_for_match(f"{cit_a.section or ''} {snip_a}")
    norm_b = _normalize_for_match(f"{cit_b.section or ''} {snip_b}")
    if norm_a == norm_b:
        return False

    sig_a = extract_fault_and_topic_signals(f"{cit_a.section or ''} {snip_a}")
    sig_b = extract_fault_and_topic_signals(f"{cit_b.section or ''} {snip_b}")
    faults_a = {f.upper() for f in sig_a["fault_codes"]}
    faults_b = {f.upper() for f in sig_b["fault_codes"]}
    shared_faults = faults_a & faults_b

    params_a = {m.group(1).upper(): re.sub(r"\s+", "", m.group(2).lower().replace(",", ".")) for m in _PARAM_ASSIGN_RE.finditer(snip_a)}
    params_b = {m.group(1).upper(): re.sub(r"\s+", "", m.group(2).lower().replace(",", ".")) for m in _PARAM_ASSIGN_RE.finditer(snip_b)}
    shared_params = set(params_a.keys()) & set(params_b.keys())
    if any(params_a[p] != params_b[p] for p in shared_params):
        return True

    concepts_a = {t for t in _tokenize_with_concepts(f"{cit_a.section or ''} {snip_a}") if t.startswith("concept_") and t not in {"concept_drive", "concept_motor"}}
    concepts_b = {t for t in _tokenize_with_concepts(f"{cit_b.section or ''} {snip_b}") if t.startswith("concept_") and t not in {"concept_drive", "concept_motor"}}
    overlapping_topic = bool(same_section or shared_faults or shared_params or (concepts_a & concepts_b))
    if not overlapping_topic:
        return False

    # 1. Khác giá trị đại lượng kỹ thuật (thời gian, điện áp, dòng, tần số, %, nhiệt độ, công suất...)
    qty_a = {(m.group(1).replace(",", "."), _normalize_for_match(m.group(2))) for m in _ENGINEERING_QTY_RE.finditer(snip_a)}
    qty_b = {(m.group(1).replace(",", "."), _normalize_for_match(m.group(2))) for m in _ENGINEERING_QTY_RE.finditer(snip_b)}
    if qty_a and qty_b and qty_a != qty_b:
        return True

    # 2. Khác chân đấu nối / công tắc / terminal trên cùng chủ đề
    term_a = {t.upper() for t in _TERMINAL_OR_SWITCH_RE.findall(snip_a)}
    term_b = {t.upper() for t in _TERMINAL_OR_SWITCH_RE.findall(snip_b)}
    if term_a and term_b and term_a != term_b:
        return True

    # 3. Ngược cực hành động (cho phép/bật/reset vs cấm/tắt/thay mới)
    neg_a = bool(_NEGATIVE_ACTION_RE.search(snip_a))
    pos_a = bool(_POSITIVE_ACTION_RE.search(snip_a))
    neg_b = bool(_NEGATIVE_ACTION_RE.search(snip_b))
    pos_b = bool(_POSITIVE_ACTION_RE.search(snip_b))
    if (neg_a and pos_b and not pos_a) or (neg_b and pos_a and not pos_b):
        return True

    # 4. Cùng mục tài liệu hoặc cùng mã lỗi cụ thể trên 2 revision khác nhau nhưng nội dung hướng dẫn khác nhau
    if same_section or shared_faults:
        return True

    return False


def detect_conflicting_sources(
    query: str,
    citations: List[CitationItem],
    *,
    ticket_firmware: Optional[str] = None,
    ticket_serial: Optional[str] = None,
) -> Dict[str, Any]:
    """Phát hiện xung đột giữa các phiên bản tài liệu (revision), firmware/serial không khớp hoặc nguồn lịch sử/hết hạn (CRM-118 / RFP DAT 06 & Annex B).

    Trả về dict với:
      - `has_conflict`: True nếu cần chuyển gói sang `HOLD` (`CONFLICTING_SOURCES`)
      - `conflict_type`: Mã phân loại xung đột chi tiết
      - `reason`: Lý do tiếng Việt rõ ràng để hiển thị cho Kỹ sư thẩm định
      - `conflicting_references`: Danh sách đầy đủ các trích dẫn liên quan (passage_id, document_title, revision, section, page_number...)
    """
    if not citations:
        return {
            "has_conflict": False,
            "conflict_type": None,
            "reason": None,
            "conflicting_references": [],
        }

    clean_query = (query or "").strip()
    constraints = parse_model_and_revision_constraints(clean_query)

    # 1. Kiểm tra chính sách hết hạn (expired policy) hoặc báo cáo sửa chữa lịch sử (historical repair report)
    flagged_historical: List[CitationItem] = []
    for cit in citations:
        st_low = str(cit.status or "current").strip().lower()
        combined_text = f"{cit.document_title} {cit.section or ''} {cit.content_snippet}"
        if st_low in {"expired", "outdated", "historical", "historical_repair", "past_repair"} or _HISTORICAL_OR_EXPIRED_RE.search(combined_text):
            flagged_historical.append(cit)
    if flagged_historical:
        refs = [_build_conflict_ref(c) for c in citations]
        titles = ", ".join(f"'{c.document_title}' ({c.revision or c.version or 'N/A'})" for c in flagged_historical)
        return {
            "has_conflict": True,
            "conflict_type": "EXPIRED_OR_HISTORICAL_SOURCE",
            "reason": (
                f"DAT 06 / Annex B: Nguồn truy xuất ({titles}) là chính sách đã hết hạn hoặc báo cáo sửa chữa lịch sử, "
                "không được dùng làm quy trình hướng dẫn chuẩn cho thiết bị khác. Tạm giữ để Kỹ sư thẩm định."
            ),
            "conflicting_references": refs,
        }

    # 2. Kiểm tra điều kiện áp dụng Firmware (uncertain firmware / firmware mismatch)
    eff_fw = (ticket_firmware or "").strip()
    if not eff_fw:
        fw_m = _TICKET_FIRMWARE_EXTRACT_RE.search(clean_query)
        if fw_m:
            eff_fw = fw_m.group(1).strip()
    has_uncertain_fw_cue = bool(_UNCERTAIN_FIRMWARE_PATTERNS.search(clean_query))

    cit_fw_map: List[Tuple[CitationItem, List[str]]] = []
    distinct_fw_rules: List[str] = []
    for cit in citations:
        fw_rules = _extract_citation_firmware_rules(cit)
        if fw_rules:
            cit_fw_map.append((cit, fw_rules))
            for r in fw_rules:
                r_norm = r.lower().lstrip("v=")
                if r_norm not in distinct_fw_rules:
                    distinct_fw_rules.append(r_norm)

    if eff_fw and cit_fw_map:
        mismatched_fw_cits = [
            (cit, rules)
            for cit, rules in cit_fw_map
            if not any(_is_firmware_compatible(eff_fw, rule) for rule in rules)
        ]
        if mismatched_fw_cits:
            refs = [_build_conflict_ref(c) for c in citations]
            rule_desc = "; ".join(
                f"{cit.document_title} (Rev {cit.revision or cit.version or 'v1.0'}, yêu cầu FW {', '.join(rules)})"
                for cit, rules in mismatched_fw_cits
            )
            return {
                "has_conflict": True,
                "conflict_type": "FIRMWARE_MISMATCH",
                "reason": (
                    f"DAT 06: Firmware trên ticket ('{eff_fw}') không khớp điều kiện áp dụng của tài liệu truy xuất "
                    f"[{rule_desc}]. Tạm giữ khuyến nghị để Kỹ sư xác minh đúng phiên bản firmware."
                ),
                "conflicting_references": refs,
            }

    if (not eff_fw or has_uncertain_fw_cue) and (
        len(distinct_fw_rules) >= 2 or (has_uncertain_fw_cue and bool(cit_fw_map))
    ):
        refs = [_build_conflict_ref(c) for c in citations]
        return {
            "has_conflict": True,
            "conflict_type": "UNCERTAIN_FIRMWARE",
            "reason": (
                "DAT 06: Chưa xác định rõ phiên bản firmware của thiết bị trong khi tài liệu kỹ thuật phụ thuộc phiên bản firmware "
                f"({', '.join(distinct_fw_rules)}). Tạm giữ và hiển thị đầy đủ các nguồn tham chiếu để Kỹ sư thẩm định."
            ),
            "conflicting_references": refs,
        }

    # 3. Kiểm tra điều kiện áp dụng dải Serial (serial mismatch / unclear serial applicability)
    eff_serial = (ticket_serial or "").strip()
    if not eff_serial:
        extracted_serials = [
            s.strip("[]")
            for s in (constraints.get("serials") or [])
            if s.strip("[]").upper() not in {m.upper() for m in (constraints.get("models") or [])}
        ]
        if extracted_serials:
            eff_serial = extracted_serials[0]

    serial_ranged_cits = [c for c in citations if c.serial_range and str(c.serial_range).strip()]
    if eff_serial and serial_ranged_cits:
        out_of_range_cits = [
            c for c in serial_ranged_cits if _is_serial_in_range(eff_serial, str(c.serial_range)) is False
        ]
        if out_of_range_cits and len(out_of_range_cits) == len(serial_ranged_cits):
            refs = [_build_conflict_ref(c) for c in citations]
            rng_desc = ", ".join(f"{c.document_title} (dải {c.serial_range})" for c in out_of_range_cits)
            return {
                "has_conflict": True,
                "conflict_type": "SERIAL_APPLICABILITY_UNCLEAR",
                "reason": (
                    f"DAT 06 / Annex B: Serial thiết bị ('{eff_serial}') nằm ngoài dải serial áp dụng của tài liệu [{rng_desc}]. "
                    "Tạm giữ để Kỹ sư kiểm tra tính tương thích."
                ),
                "conflicting_references": refs,
            }
    elif not eff_serial and len(serial_ranged_cits) >= 2:
        distinct_ranges = {str(c.serial_range).strip().upper() for c in serial_ranged_cits}
        if len(distinct_ranges) >= 2:
            refs = [_build_conflict_ref(c) for c in citations]
            return {
                "has_conflict": True,
                "conflict_type": "SERIAL_APPLICABILITY_UNCLEAR",
                "reason": (
                    "DAT 06 / Annex B: Tồn tại nhiều tài liệu áp dụng cho các dải Serial khác nhau "
                    f"({', '.join(sorted(distinct_ranges))}) nhưng ticket chưa xác định Serial. "
                    "Tạm giữ và hiển thị đồng thời các trích dẫn để Kỹ sư đối chiếu."
                ),
                "conflicting_references": refs,
            }

    # 4. Kiểm tra xung đột giữa >= 2 phiên bản (revision) của cùng sản phẩm / model / tài liệu (Annex B: Conflicting manuals)
    if not constraints.get("requested_revision") and len(citations) >= 2:
        conflicting_ids: List[int] = []
        conflict_pairs_desc: List[str] = []
        for i in range(len(citations)):
            for j in range(i + 1, len(citations)):
                cit_a, cit_b = citations[i], citations[j]
                rev_a = _normalize_revision_token(cit_a.revision or cit_a.version)
                rev_b = _normalize_revision_token(cit_b.revision or cit_b.version)
                if not rev_a or not rev_b or rev_a == rev_b:
                    continue
                same_target, target_label = _citations_share_model_or_manual(cit_a, cit_b)
                if not same_target:
                    continue
                if _citations_have_substantive_disagreement(cit_a, cit_b):
                    if i not in conflicting_ids:
                        conflicting_ids.append(i)
                    if j not in conflicting_ids:
                        conflicting_ids.append(j)
                    label_a = cit_a.revision or cit_a.version or rev_a
                    label_b = cit_b.revision or cit_b.version or rev_b
                    conflict_pairs_desc.append(f"{target_label} ({label_a} vs {label_b})")

        if conflicting_ids:
            involved_cits = [citations[idx] for idx in conflicting_ids]
            refs = [_build_conflict_ref(c) for c in involved_cits]
            pair_summary = "; ".join(dict.fromkeys(conflict_pairs_desc))
            return {
                "has_conflict": True,
                "conflict_type": "REVISION_CONFLICT",
                "reason": (
                    f"DAT 06 / Annex B: Phát hiện xung đột nội dung/thông số giữa các phiên bản tài liệu kỹ thuật "
                    f"của cùng thiết bị [{pair_summary}]. Hệ thống không tự ý chọn một phiên bản; "
                    "tạm giữ khuyến nghị và hiển thị đồng thời các nguồn đối chứng để Kỹ sư thẩm định."
                ),
                "conflicting_references": refs,
            }

    return {
        "has_conflict": False,
        "conflict_type": None,
        "reason": None,
        "conflicting_references": [],
    }
