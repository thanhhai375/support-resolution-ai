# CRM Support Resolution Copilot

Hệ thống CRM hỗ trợ giải quyết yêu cầu khách hàng, tích hợp AI Copilot.

---

## Cấu trúc thư mục

```
support-resolution-ai/
├── backend/        # Backend API
├── frontend/       # Giao diện người dùng
├── camunda/        # BPMN workflow
├── docs/
│   ├── database/   # Schema, ERD
│   ├── wireframe/  # Figma
│   └── test-cases/ # Test cases
└── .github/
    └── workflows/  # CI/CD
```

---

## Hướng dẫn chạy local

> ⏳ Cập nhật sau khi team chốt tech stack

---

## Jira

🔗 [Copilot Service CRM - Backlog](https://support-copilot-team.atlassian.net/jira/software/projects/CRM/boards/1/backlog)

## Production Docker Compose (CRM-81)

The production stack includes PostgreSQL, schema initialization, Operaton, FastAPI, and the React/Nginx frontend. From the repository root:

```bash
cp .env.example .env
# Edit .env and replace the example passwords and JWT secret.
docker compose up -d --build
```

Open the frontend at `http://localhost`, the backend at `http://localhost:8000`, and Operaton REST at `http://localhost:8088/engine-rest`. Inside Docker, the backend connects to PostgreSQL at `db:5432` and Operaton at `http://operaton:8080/engine-rest`. See [CRM-81 deployment notes](docs/infra/CRM-81-operaton-production-compose.md).
