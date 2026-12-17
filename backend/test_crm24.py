"""Script test độc lập cho Task CRM-24: Copilot Engine (Incident Analysis & Evidence Extraction)."""

import asyncio
import os
import sys
from pathlib import Path


def _has_external_database_config() -> bool:
    """Không ghi đè database do môi trường hoặc backend/.env cấu hình."""
    database_keys = {
        "DATABASE_URL",
        "POSTGRES_USER",
        "POSTGRES_PASSWORD",
        "POSTGRES_HOST",
        "POSTGRES_PORT",
        "POSTGRES_DB",
    }

    if any(os.environ.get(key, "").strip() for key in database_keys):
        return True

    env_file = Path(__file__).resolve().parent / ".env"
    if env_file.is_file():
        for raw_line in env_file.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue

            key, value = line.split("=", 1)
            if key.strip() in database_keys and value.strip().strip('"').strip("'"):
                return True

    return False


# Chỉ dùng SQLite khi benchmark chạy độc lập, không có DB được cấu hình.
if not _has_external_database_config():
    os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///:memory:")


from app.services.copilot_engine import CopilotEngineService


async def main() -> None:
    """Chạy kiểm thử bất đồng bộ 2 kịch bản cho CopilotEngineService."""
    # Đảm bảo hiển thị tiếng Việt UTF-8 trên Windows console
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    engine = CopilotEngineService()

    # -------------------------------------------------------------------------
    # Kịch bản 1: Ticket kỹ thuật thông thường
    # -------------------------------------------------------------------------
    scenario_1_ticket = "Biến tần báo lỗi F0022 khi tăng tốc"
    print("=" * 80)
    print(f"KỊCH BẢN 1 (Ticket thường): {scenario_1_ticket}")
    print("=" * 80)
    result_1 = await engine.analyze_ticket(scenario_1_ticket)
    print(result_1.model_dump_json(indent=2))
    print()

    # -------------------------------------------------------------------------
    # Kịch bản 2: Ticket có dấu hiệu nguy hiểm (Cháy nổ / Bốc khói)
    # -------------------------------------------------------------------------
    scenario_2_ticket = "Động cơ bốc khói và có tiếng nổ nhẹ"
    print("=" * 80)
    print(f"KỊCH BẢN 2 (Ticket nguy hiểm): {scenario_2_ticket}")
    print("=" * 80)
    result_2 = await engine.analyze_ticket(scenario_2_ticket)
    print(result_2.model_dump_json(indent=2))


if __name__ == "__main__":
    asyncio.run(main())
