"""Pydantic schemas for Copilot Engine & Support Package (Tasks CRM-24 & CRM-28)."""

from enum import Enum
from typing import Any, List, Optional
from uuid import UUID

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, field_validator, model_validator


class IntentEnum(str, Enum):
    """Phân loại ý định (Intent) theo 3 danh mục chuẩn SongNhat."""

    DOCUMENT_REQUEST = "DOCUMENT_REQUEST"
    SERVICE_PROGRESS = "SERVICE_PROGRESS"
    TECHNICAL_ESCALATION = "TECHNICAL_ESCALATION"


class CitationItem(BaseModel):
    """Thông tin trích dẫn bằng chứng từ tài liệu kỹ thuật."""

    document_title: str = Field(
        ...,
        description="Tên tài liệu kỹ thuật hoặc hướng dẫn sử dụng",
        examples=["SINAMICS G120 Operating Instructions"],
    )
    page_number: int = Field(
        ...,
        ge=1,
        description="Số trang trong tài liệu trích dẫn",
        examples=[142],
    )
    content_snippet: str = Field(
        ...,
        description="Đoạn nội dung trích xuất làm bằng chứng kỹ thuật",
    )
    section: Optional[str] = Field(
        default=None,
        description="Mục tài liệu hoặc chương trích dẫn (DAT 08)",
        examples=["4.2 - Electrical Connection & Starting Troubleshooting"],
    )
    version: Optional[str] = Field(
        default=None,
        description="Phiên bản tài liệu kỹ thuật",
        examples=["Rev. G (2025)"],
    )
    revision: Optional[str] = Field(
        default=None,
        description="Phiên bản revision tài liệu (DAT 04 / CRM-61)",
        examples=["Rev. G (2025)"],
    )
    passage_id: Optional[str] = Field(
        default=None,
        description="Mã định danh đoạn trích dẫn trong cơ sở dữ liệu",
    )
    document_code: Optional[str] = Field(
        default=None,
        description="Mã hiệu tài liệu kỹ thuật",
        examples=["3GZF500730-87"],
    )
    status: Optional[str] = Field(
        default=None,
        description="Trạng thái hiệu lực nguồn (current, draft, superseded, withdrawn)",
        examples=["current"],
    )
    effective_date: Optional[str] = Field(
        default=None,
        description="Ngày hiệu lực của tài liệu/đoạn trích (DAT 08)",
        examples=["2025-01-15"],
    )
    deep_link: Optional[str] = Field(
        default=None,
        description="Liên kết trực tiếp tới tài liệu gốc (DAT 05)",
    )
    stable_ref: Optional[str] = Field(
        default=None,
        description="Tham chiếu ổn định để tra cứu thủ công khi không có deep_link (DAT 05)",
    )
    supersession_ref: Optional[str] = Field(
        default=None,
        description="Mã/tham chiếu tài liệu thay thế nếu đã superseded (DAT 04 / DAT 08)",
    )
    product_model: Optional[str] = Field(
        default=None,
        description="Model sản phẩm áp dụng",
        examples=["SD700"],
    )
    serial_range: Optional[str] = Field(
        default=None,
        description="Dải serial áp dụng",
        examples=["SN1000-SN5000"],
    )
    has_diagram: Optional[bool] = Field(
        default=None,
        description="Cờ metadata xác nhận đoạn trích chứa sơ đồ gốc (DAT 05 / CRM-130)",
    )
    has_table: Optional[bool] = Field(
        default=None,
        description="Cờ metadata xác nhận đoạn trích chứa bảng thông số kỹ thuật (DAT 05 / CRM-130)",
    )
    missing_diagram: Optional[bool] = Field(
        default=None,
        description="Cờ metadata đánh dấu đoạn trích thiếu sơ đồ gốc (DAT 05 / CRM-148)",
    )
    truncated_table: Optional[bool] = Field(
        default=None,
        description="Cờ metadata đánh dấu bảng thông số trong đoạn trích bị cắt cụt (DAT 05 / CRM-148)",
    )
    applicable_firmware: Optional[str] = Field(
        default=None,
        description="Phiên bản hoặc dải firmware áp dụng của đoạn tài liệu (DAT 06)",
        examples=["v2.4+"],
    )

    @model_validator(mode="after")
    def populate_citation_defaults(self) -> "CitationItem":
        """Đồng bộ revision/version và tạo stable_ref mặc định khi thiếu deep_link."""
        self.revision = (self.revision or "").strip() or None
        self.version = (self.version or "").strip() or None
        if self.revision is None and self.version is not None:
            self.revision = self.version
        elif self.version is None and self.revision is not None:
            self.version = self.revision
        elif self.version is None and self.revision is None:
            self.version = "v1.0"
            self.revision = "v1.0"

        if not self.deep_link and not self.stable_ref:
            rev_label = self.revision or self.version or "v1.0"
            sec_label = self.section or "General"
            self.stable_ref = (
                f"{self.document_title} | Rev {rev_label} | Mục {sec_label} | Trang {self.page_number}"
            )
        return self


class CaseSummary(BaseModel):
    """Tóm tắt có cấu trúc về sự cố kỹ thuật của khách hàng."""

    reported_symptom: str = Field(
        ...,
        description="Triệu chứng sự cố do khách hàng báo cáo",
    )
    confirmed_observation: Optional[str] = Field(
        default=None,
        description="Các quan sát kỹ thuật đã được xác nhận từ mô tả hoặc tài liệu",
    )
    outstanding_questions: Optional[str] = Field(
        default=None,
        description="Các câu hỏi hoặc thông tin cần làm rõ thêm với khách hàng",
    )


class CopilotAnalyzeRequest(BaseModel):
    """Yêu cầu phân tích ticket độc lập từ Frontend hoặc API."""

    model_config = ConfigDict(populate_by_name=True)

    ticket_description: Optional[str] = Field(
        default=None,
        description="Nội dung tiêu đề hoặc mô tả sự cố kỹ thuật của ticket",
        examples=["Biến tần báo lỗi F0022 khi tăng tốc"],
    )
    ticket_id: Optional[UUID] = Field(
        default=None,
        description="Mã định danh ticket (nếu có để lưu kết quả vào CSDL)",
    )
    product_id: Optional[UUID] = Field(
        default=None,
        description="Mã định danh nhóm sản phẩm liên quan (Motors / Drives)",
    )
    limit: Optional[int] = Field(
        default=3,
        ge=1,
        le=10,
        description="Số lượng trích dẫn tài liệu tối đa cần truy xuất",
    )
    internal_notes: Optional[Any] = Field(
        default=None,
        description="Ghi chú xử lý nội bộ (tự động bị loại bỏ khỏi customer_draft theo DAT 07)",
    )
    approved_commercial_decision: Optional[dict[str, Any]] = Field(
        default=None,
        validation_alias=AliasChoices("approved_commercial_decision", "authoritative_decision"),
        description="Quyết định thương mại/bảo hành có cấu trúc đã phê duyệt kèm ngày & nguồn xác thực (SUP 06)",
    )


class CopilotPackageResponse(BaseModel):
    """Gói Support Package đầy đủ 5 thành phần bắt buộc + cờ an toàn (Task CRM-28 & SUP-01 - SUP-08)."""

    model_config = ConfigDict(populate_by_name=True, protected_namespaces=())

    intent: IntentEnum = Field(
        ...,
        description="Ý định chính của ticket sau khi phân loại (DOCUMENT_REQUEST, SERVICE_PROGRESS, TECHNICAL_ESCALATION)",
    )
    summary: CaseSummary = Field(
        ...,
        description="Bản tóm tắt sự cố có cấu trúc (reported_symptom, confirmed_observation, outstanding_questions)",
    )
    missing_facts: List[str] = Field(
        default_factory=list,
        description="Danh sách các thông tin kỹ thuật còn thiếu (Mã Serial, Firmware, Tải, v.v.)",
    )
    citations: List[CitationItem] = Field(
        default_factory=list,
        description="Danh sách các trích dẫn bằng chứng từ cơ sở tri thức (knowledge_passages)",
    )
    next_step: str = Field(
        default="Chuyển kỹ sư chuyên trách kiểm tra.",
        description="Hành động xử lý tiếp theo đề xuất cho kỹ thuật viên",
    )
    draft: str = Field(
        ...,
        description="Bản nháp phản hồi khách hàng bằng tiếng Việt trung tính, bắt buộc dưới 180 từ",
    )
    draft_response: Optional[str] = Field(
        default=None,
        description="Alias tương thích ngược với Task CRM-24",
    )
    draft_reply: Optional[str] = Field(
        default=None,
        description="Alias tương thích với Postman Collection TC-22 & TC-25",
    )
    customer_draft: Optional[str] = Field(
        default=None,
        description="Bản nháp phản hồi khách hàng đã lọc ngữ cảnh DAT 07 và kiểm soát SUP 06",
    )
    internal_summary: Optional[str] = Field(
        default=None,
        description="Bản tóm tắt xử lý nội bộ dành riêng cho nhân viên hỗ trợ / kỹ sư (Annex A Fig. 1 / DAT 07)",
    )
    is_hazard_escalated: bool = Field(
        default=False,
        description="Cờ đánh dấu ngắt an toàn khẩn cấp khi phát hiện nguy cơ cháy nổ/điện giật/khói",
    )
    status: str = Field(
        default="COMPLETED",
        description="Trạng thái xử lý Support Package (COMPLETED hoặc HOLD khi vượt ngân sách/lỗi provider)",
    )
    hold_reason: Optional[str] = Field(
        default=None,
        description="Lý do cách ly an toàn (HOLD) khi vượt Token Budget Cap, vượt số call hoặc lỗi provider",
    )
    hold_reason_code: Optional[str] = Field(
        default=None,
        description="Mã lý do HOLD chuẩn hóa (CONTEXT_CAP_EXCEEDED, BUDGET_EXHAUSTED, PACKAGE_CALL_CAP_EXCEEDED, ...)",
    )
    manual_fallback: Optional[dict[str, Any]] = Field(
        default=None,
        description="Payload hướng dẫn fallback thủ công (search_keywords, response_template) khi HOLD (SUP 08)",
    )
    grounding_score: float = Field(
        default=1.0,
        ge=0.0,
        le=1.0,
        description="Tỷ lệ thông tin kỹ thuật trong draft có passage_id đối chứng thực tế (mục tiêu >= 0.95)",
    )
    model_version: Optional[str] = Field(
        default="songnhat-copilot-v2.1",
        description="Phiên bản mô hình AI xử lý gói hỗ trợ",
    )
    prompt_version: Optional[str] = Field(
        default="songnhat-rfp-prompt-v2.1",
        description="Phiên bản mẫu prompt áp dụng",
    )
    token_usage: dict[str, int] = Field(
        default_factory=lambda: {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0},
        description="Thống kê số lượng token đầu vào, đầu ra và tổng số token sử dụng",
    )
    retrieval_latency_ms: float = Field(
        default=0.0,
        ge=0.0,
        description="Thời gian truy xuất tri thức và lọc tính áp dụng tính bằng mili-giây (OPS 02)",
    )
    generation_latency_ms: float = Field(
        default=0.0,
        ge=0.0,
        description="Thời gian lọc ngữ cảnh khách hàng, sinh phản hồi và hậu kiểm tính bằng mili-giây (OPS 02)",
    )
    latency_ms: float = Field(
        default=0.0,
        ge=0.0,
        description="Tổng thời gian xử lý gói hỗ trợ tính bằng mili-giây",
    )
    estimated_cost_vnd: float = Field(
        default=0.0,
        ge=0.0,
        description="Chi phí VND ước tính cho gói/lượt thực thi Copilot (OPS 06 / Annex E)",
    )
    telemetry: dict[str, Any] = Field(
        default_factory=dict,
        description="Đối tượng telemetry tổng hợp chuẩn OPS 02 (retrieval_latency_ms, generation_latency_ms, latency_ms, token_usage, model_version, prompt_version)",
    )
    quarantined_passages: List[dict[str, Any]] = Field(
        default_factory=list,
        description="Danh sách các passage bị cách ly kèm lý do (vượt giới hạn ký tự hoặc token budget)",
    )
    conflicting_references: List[dict[str, Any]] = Field(
        default_factory=list,
        description="Danh sách các nguồn tài liệu/revision xung đột để Kỹ sư đối chiếu trực tiếp (DAT 06 / Annex B)",
    )
    procedural_metadata: Optional[dict[str, Any]] = Field(
        default=None,
        description="Metadata xác minh quy trình Whitelist đã ký (CRM-94 / CRM-96)",
    )
    whitelist_verification: Optional[dict[str, Any]] = Field(
        default=None,
        description="Alias tương thích của procedural_metadata cho Frontend (CRM-96)",
    )
    commercial_routing: Optional[dict[str, Any]] = Field(
        default=None,
        description="Metadata rào chắn và định tuyến chủ thẩm quyền cam kết thương mại / bảo hành (SUP 06)",
    )
    superseded_warnings: List[dict[str, Any]] = Field(
        default_factory=list,
        description="Danh sách cảnh báo tài liệu hết hiệu lực (superseded/withdrawn) đã bị chặn khỏi citations kèm tham chiếu bản thay thế (DAT 04 / DAT 08 / DEMO-03)",
    )
    has_superseded_source: bool = Field(
        default=False,
        description="Cờ cảnh báo phát hiện nguồn superseded/withdrawn liên quan đã bị loại khỏi kết quả đề xuất (DEMO-03)",
    )
    source_versions: dict[str, str] = Field(
        default_factory=dict,
        description="Bản đồ phiên bản/revision của các nguồn tài liệu đã trích dẫn (REV 02 / CRM-136)",
    )
    approval_expires_at: Optional[str] = Field(
        default=None,
        description="Mốc hết hạn phê duyệt ISO-8601 sau 1 ngày làm việc (khi đã phê duyệt, REV 02)",
    )
    has_superseded_sources: bool = Field(
        default=False,
        description="Cờ cảnh báo khi phát hiện nguồn trích dẫn đã hết hiệu lực / superseded (DAT 04)",
    )
    superseded_sources: List[dict[str, Any]] = Field(
        default_factory=list,
        description="Danh sách nguồn tài liệu đã superseded kèm supersession_ref nếu có (DAT 04 / CRM-136)",
    )
    superseded_warning: Optional[str] = Field(
        default=None,
        description="Thông điệp cảnh báo nguồn tài liệu đã bị thay thế (superseded) cho nhân viên/kỹ sư",
    )

    @model_validator(mode="before")
    @classmethod
    def sync_draft_fields(cls, data: Any) -> Any:
        """Đồng bộ các thuộc tính draft, customer_draft, draft_response, draft_reply và procedural_metadata."""
        if isinstance(data, dict):
            # Lấy nội dung draft từ bất kỳ trường nào có sẵn
            content = (
                data.get("draft")
                or data.get("customer_draft")
                or data.get("draft_response")
                or data.get("draft_reply")
                or ""
            )
            if not data.get("draft"):
                data["draft"] = content
            if not data.get("customer_draft"):
                data["customer_draft"] = content
            if not data.get("draft_response"):
                data["draft_response"] = content
            if "draft_reply" not in data or data["draft_reply"] is None:
                # Postman TC-25 yêu cầu draft_reply rỗng khi có nguy hiểm
                if data.get("is_hazard_escalated", False):
                    data["draft_reply"] = ""
                else:
                    data["draft_reply"] = content
            proc_meta = data.get("procedural_metadata") or data.get("whitelist_verification")
            if proc_meta is not None:
                data["procedural_metadata"] = proc_meta
                data["whitelist_verification"] = proc_meta
        return data

    @model_validator(mode="after")
    def populate_telemetry_object(self) -> "CopilotPackageResponse":
        """Đảm bảo object `telemetry` luôn chứa đủ retrieval_latency_ms, generation_latency_ms và latency_ms (OPS 02)."""
        ret_ms = round(max(0.0, float(self.retrieval_latency_ms or 0.0)), 2)
        gen_ms = round(max(0.0, float(self.generation_latency_ms or 0.0)), 2)
        tot_ms = round(max(0.0, float(self.latency_ms or 0.0)), 2)
        if tot_ms == 0.0 and (ret_ms > 0.0 or gen_ms > 0.0):
            tot_ms = round(ret_ms + gen_ms, 2)
            self.latency_ms = tot_ms
        self.retrieval_latency_ms = ret_ms
        self.generation_latency_ms = gen_ms

        merged_tel = dict(self.telemetry or {})
        merged_tel.update(
            {
                "retrieval_latency_ms": self.retrieval_latency_ms,
                "generation_latency_ms": self.generation_latency_ms,
                "latency_ms": self.latency_ms,
                "model_version": self.model_version,
                "prompt_version": self.prompt_version,
                "token_usage": dict(self.token_usage or {}),
                "grounding_score": float(self.grounding_score),
            }
        )
        self.telemetry = merged_tel
        if self.customer_draft is None:
            self.customer_draft = self.draft

        if not self.source_versions and self.citations:
            derived_versions: dict[str, str] = {}
            for idx, cit in enumerate(self.citations):
                ver = (cit.version or "").strip()
                rev = (cit.revision or "").strip()
                if ver and rev and rev != ver:
                    sig = f"{ver} (rev {rev})"
                else:
                    sig = rev or ver or "v1.0"
                pid = (cit.passage_id or "").strip()
                dcode = (cit.document_code or "").strip()
                if pid:
                    derived_versions[pid] = sig
                if dcode:
                    derived_versions[dcode] = sig
                if not pid and not dcode:
                    derived_versions[(cit.document_title or f"source_{idx}").strip()] = sig
            self.source_versions = derived_versions

        if not self.superseded_sources and self.citations:
            detected_superseded: List[dict[str, Any]] = []
            for cit in self.citations:
                if str(cit.status or "").strip().lower() == "superseded":
                    detected_superseded.append(
                        {
                            "passage_id": cit.passage_id,
                            "document_code": cit.document_code,
                            "document_title": cit.document_title,
                            "version": cit.version,
                            "revision": cit.revision,
                            "status": "superseded",
                            "supersession_ref": cit.supersession_ref,
                        }
                    )
            if detected_superseded:
                self.superseded_sources = detected_superseded

        if self.superseded_warnings and not self.superseded_sources:
            self.superseded_sources = [dict(item) for item in self.superseded_warnings if isinstance(item, dict)]
        elif self.superseded_sources and not self.superseded_warnings:
            self.superseded_warnings = [dict(item) for item in self.superseded_sources if isinstance(item, dict)]
        elif self.superseded_warnings and self.superseded_sources:
            merged_sup: List[dict[str, Any]] = []
            seen_sup: set[str] = set()
            for item in list(self.superseded_warnings) + list(self.superseded_sources):
                if not isinstance(item, dict):
                    continue
                skey = str(
                    item.get("passage_id")
                    or item.get("document_code")
                    or item.get("document_title")
                    or item.get("warning_message")
                    or ""
                )
                if skey and skey in seen_sup:
                    continue
                if skey:
                    seen_sup.add(skey)
                merged_sup.append(dict(item))
            self.superseded_warnings = merged_sup
            self.superseded_sources = [dict(item) for item in merged_sup]

        if self.superseded_sources:
            self.has_superseded_sources = True
            self.has_superseded_source = True
            if not self.superseded_warning:
                labels: List[str] = []
                for item in self.superseded_sources:
                    doc_label = item.get("document_code") or item.get("document_title") or item.get("passage_id") or "Tài liệu"
                    rev_label = item.get("revision") or item.get("version") or ""
                    ref_label = item.get("supersession_ref")
                    part = f"{doc_label} ({rev_label})" if rev_label else str(doc_label)
                    if ref_label:
                        part += f" -> thay thế bởi {ref_label}"
                    labels.append(part)
                self.superseded_warning = (
                    "Cảnh báo tài liệu hết hiệu lực (superseded): "
                    + "; ".join(labels)
                    + ". Vui lòng đối chiếu phiên bản hiện hành trước khi phê duyệt."
                )
        else:
            self.has_superseded_source = bool(self.has_superseded_source or self.superseded_warnings)
            self.has_superseded_sources = bool(self.has_superseded_sources or self.has_superseded_source)
        return self

    @field_validator("draft", "draft_response", "customer_draft")
    @classmethod
    def validate_word_limit(cls, value: Optional[str]) -> Optional[str]:
        """Đảm bảo bản nháp phản hồi không vượt quá 180 từ."""
        if value:
            word_count = len(value.split())
            if word_count >= 180:
                raise ValueError(
                    f"Bản nháp phản hồi phải dưới 180 từ (hiện tại: {word_count} từ)."
                )
        return value


# Alias SupportPackageOut theo chuẩn SongNhat RFP
SupportPackageOut = CopilotPackageResponse


# =============================================================================
# CRM-92 (REV 02 / REV 04 / REV 05 / REV 07): OUTCOME LIFECYCLE SCHEMAS
# =============================================================================
class OutcomeStatusEnum(str, Enum):
    """9 trạng thái vòng đời đầu ra tách biệt hoàn toàn với trạng thái đóng ticket (REV 05)."""

    DRAFT = "draft"
    APPROVED = "approved"
    EXPORTED = "exported"
    ACTION_REPORTED = "action_reported"
    ACTION_VERIFIED = "action_verified"
    AWAITING_CUSTOMER = "awaiting_customer"
    CUSTOMER_CONFIRMED_RESOLVED = "customer_confirmed_resolved"
    ADMINISTRATIVELY_CLOSED = "administratively_closed"
    REOPENED = "reopened"


VALID_OUTCOME_STATUSES = tuple(item.value for item in OutcomeStatusEnum)
EVIDENCE_REQUIRED_OUTCOMES = {
    OutcomeStatusEnum.ACTION_REPORTED.value,
    OutcomeStatusEnum.CUSTOMER_CONFIRMED_RESOLVED.value,
}


class OutcomeUpdateRequest(BaseModel):
    """Payload cập nhật vòng đời đầu ra PATCH /api/v1/copilot/{ticket_id}/outcome (REV 04 / REV 05)."""

    model_config = ConfigDict(populate_by_name=True)

    outcome_status: OutcomeStatusEnum = Field(
        ...,
        description="Một trong 9 trạng thái vòng đời đầu ra tách biệt với trạng thái ticket",
    )
    actor: Optional[str] = Field(
        default=None,
        description="Người thực hiện/ghi nhận xác nhận (bắt buộc với action_reported & customer_confirmed_resolved)",
    )
    timestamp: Optional[str] = Field(
        default=None,
        description="Thời điểm xác nhận ISO-8601 (bắt buộc với action_reported & customer_confirmed_resolved)",
    )
    evidence_source: Optional[str] = Field(
        default=None,
        description="Nguồn chứng cứ xác nhận (bắt buộc với action_reported & customer_confirmed_resolved)",
    )
    note: Optional[str] = Field(
        default=None,
        description="Ghi chú bổ sung (tùy chọn)",
    )

    @model_validator(mode="before")
    @classmethod
    def normalize_outcome_aliases(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        normalized = dict(data)
        if "outcome_status" not in normalized and "outcomeStatus" in normalized:
            normalized["outcome_status"] = normalized["outcomeStatus"]
        if isinstance(normalized.get("outcome_status"), str):
            normalized["outcome_status"] = normalized["outcome_status"].strip().lower()
        if "actor" not in normalized:
            for k in ("recorded_by", "recordedBy"):
                if k in normalized:
                    normalized["actor"] = normalized[k]
                    break
        if "timestamp" not in normalized:
            for k in ("recorded_at", "recordedAt", "confirmed_at", "confirmedAt"):
                if k in normalized:
                    normalized["timestamp"] = normalized[k]
                    break
        if "evidence_source" not in normalized:
            for k in ("evidenceSource", "source"):
                if k in normalized:
                    normalized["evidence_source"] = normalized[k]
                    break
        if "note" not in normalized and "notes" in normalized:
            normalized["note"] = normalized["notes"]
        return normalized

    @model_validator(mode="after")
    def validate_mandatory_evidence(self) -> "OutcomeUpdateRequest":
        from datetime import datetime

        status_val = self.outcome_status.value
        clean_actor = (self.actor or "").strip() or None
        clean_ts = (self.timestamp or "").strip() or None
        clean_src = (self.evidence_source or "").strip() or None
        clean_note = (self.note or "").strip() or None

        if clean_ts is not None:
            iso_candidate = clean_ts.replace("Z", "+00:00")
            try:
                datetime.fromisoformat(iso_candidate)
            except ValueError as exc:
                raise ValueError(f"Invalid ISO-8601 timestamp '{clean_ts}'") from exc

        if status_val in EVIDENCE_REQUIRED_OUTCOMES:
            missing = [
                name
                for name, val in (
                    ("actor", clean_actor),
                    ("timestamp", clean_ts),
                    ("evidence_source", clean_src),
                )
                if not val
            ]
            if missing:
                raise ValueError(
                    f"Outcome '{status_val}' requires mandatory fields: {', '.join(missing)} (REV 04)"
                )

        self.actor = clean_actor
        self.timestamp = clean_ts
        self.evidence_source = clean_src
        self.note = clean_note
        return self
