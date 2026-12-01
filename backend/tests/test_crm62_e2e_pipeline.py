"""CRM-65 -- bổ sung E2E Quality Gate vào test_crm48 hiện có.

CHỈ chạy với PostgreSQL test riêng, KHÔNG chạy DB sản xuất.
Kế thừa conftest.py (e2e_client, e2e_tokens, e2e_sql) từ develop-from-main.
Không mock DB. Tạo dữ liệu thử trong cơ sở dữ liệu test.

Chạy từ thư mục backend: py -m pytest tests/test_crm62_e2e_pipeline.py -v -rs
Lưu kết quả: py -m pytest tests/test_crm62_e2e_pipeline.py -v -rs --junitxml=crm65-e2e.xml
"""
from __future__ import annotations
import uuid
import pytest
from tests.conftest import SAMPLE_CSV

NORMAL = "Xin tài liệu hướng dẫn cho biến tần SD700 lỗi E001 khi tăng tốc"
HAZARD = "Tủ điện đang bốc khói, có tia lửa, cần chuyển kỹ sư khẩn cấp"


def create_ticket(client, staff, title, description):
    res = client.post('/api/tickets', json={
        'title': title, 'description': description, 'product_code': 'DRIVES', 'priority': 'HIGH',
    }, headers=staff)
    assert res.status_code == 201, res.text
    return res.json()['id']


def test_crm65_route_contract(e2e_app):
    """Các API chính có thật trong cùng ứng dụng FastAPI."""
    paths = {(m, r.path) for r in e2e_app.routes for m in getattr(r, 'methods', [])}
    # FastAPI >= 0.163 wraps included routers in _IncludedRouter; read OpenAPI paths too.
    for path, operations in (e2e_app.openapi().get('paths') or {}).items():
        for method in operations:
            paths.add((method.upper(), path))
    for method, path in [
        ('POST', '/api/auth/login'),
        ('POST', '/api/v1/ingestion/upload'),
        ('POST', '/api/copilot/analyze'),
        ('PATCH', '/api/v1/copilot/{ticket_id}/approve'),
        ('GET', '/api/v1/copilot/{ticket_id}/export'),
    ]:
        assert (method, path) in paths, f'API thiếu: {method} {path}'


def test_crm65_staff_ingests_real_db(e2e_client, e2e_tokens, e2e_sql):
    """Đăng nhập STAFF qua fixture -> upload CSV -> xác minh passage trong PostgreSQL thật."""
    staff=e2e_tokens['staff']
    assert staff.get('Authorization', '').startswith('Bearer ')
    before=e2e_sql('SELECT count(*) FROM knowledge_passages')[0][0]
    with open(SAMPLE_CSV, 'rb') as f:
        res=e2e_client.post('/api/v1/ingestion/upload', files={'file': ('curated_knowledge_passages.csv',f,'text/csv')},data={'import_type':'increment'})
    assert res.status_code == 200, res.text
    body=res.json()
    assert body.get('db_available') is True, body
    assert body.get('inserted_rows', 0) > 0, body
    after=e2e_sql('SELECT count(*) FROM knowledge_passages')[0][0]
    assert after > before, f'Không chứng minh được CSV ghi vào DB: {before} -> {after}'


def test_crm65_copilot_hazard_and_retriever(e2e_client, e2e_tokens):
    """Safety hold và Retriever thực tế; gọi API không có process_id vẫn chưa chứng minh Camunda REST."""
    staff=e2e_tokens['staff']
    danger=e2e_client.post('/api/copilot/analyze', json={'ticket_description': HAZARD}, headers=staff)
    assert danger.status_code == 200, danger.text
    assert danger.json().get('is_hazard_escalated') is True
    normal=e2e_client.post('/api/copilot/analyze', json={'ticket_description': NORMAL}, headers=staff)
    assert normal.status_code == 200, normal.text
    body=normal.json()
    assert body.get('is_hazard_escalated') is False
    assert isinstance(body.get('citations'), list) and body['citations'], 'Retriever thiếu citation'
    for citation in body['citations']:
        assert citation.get('document_title') and citation.get('page_number', 0) >= 1


def test_crm65_engineer_approval_rbac_and_pdf(e2e_client, e2e_tokens, e2e_users):
    """Generate -> STAFF không được duyệt -> ENGINEER duyệt -> lấy PDF đã duyệt."""
    staff, engineer=e2e_tokens['staff'], e2e_tokens['engineer']
    ticket_id=create_ticket(e2e_client,staff,'CRM65 synthetic E2E',NORMAL)
    generated=e2e_client.post(f'/api/tickets/{ticket_id}/copilot/generate',json={'ticket_description':NORMAL},headers=staff)
    assert generated.status_code==200,generated.text
    denied=e2e_client.patch(f'/api/v1/copilot/{ticket_id}/approve',json={'approved_by':e2e_users['staff']['email']},headers=staff)
    assert denied.status_code==403, denied.text
    approved=e2e_client.patch(f'/api/v1/copilot/{ticket_id}/approve',json={'approved_by':e2e_users['engineer']['email']},headers=engineer)
    assert approved.status_code==200,approved.text
    assert approved.json().get('approval_status')=='APPROVED'
    assert approved.json().get('persisted') is True, 'Chưa chứng minh quyết định duyệt lưu DB'
    exported=e2e_client.get(f'/api/v1/copilot/{ticket_id}/export',headers=engineer)
    assert exported.status_code==200,exported.text[:400]
    assert exported.headers.get('content-type','').startswith('application/pdf')
    assert exported.content.startswith(b'%PDF-')
    # Kiểm tra nội dung PDF phải dựa vào text extraction, không kiểm tra secret trên bytes nén.
    try:
        from pypdf import PdfReader
        from io import BytesIO
    except ImportError:
        pytest.skip('PDF tạo thành công; cần cài pypdf để xác minh nội dung PDF')
    extracted='\n'.join(p.extract_text() or '' for p in PdfReader(BytesIO(exported.content)).pages).lower()
    for marker in ('system prompt','internal_secret','private key','ghi chú nội bộ'):
        assert marker not in extracted, f'PDF chứa chuỗi nội bộ: {marker}'


def test_crm65_camunda_real_process_requires_deployment(e2e_client, e2e_tokens):
    """Bắt buộc instance thật nếu môi trường CI được cấu hình CAMUNDA_URL.

    Nếu không có Camunda: SKIP có lý do, không được ghi PASS nghiệm thu BPMN.
    """
    import os
    if not os.environ.get('CAMUNDA_URL'):
        pytest.skip('Chưa cung cấp CAMUNDA_URL; không thể xác minh Camunda REST/BPMN E2E')
    staff=e2e_tokens['staff']
    ticket_id=create_ticket(e2e_client,staff,'CRM65 Camunda real',NORMAL)
    res=e2e_client.post('/api/copilot/analyze',json={'ticket_description':NORMAL,'ticket_id':ticket_id},headers=staff)
    assert res.status_code==200,res.text
    pid=res.json().get('process_instance_id')
    assert pid, 'CAMUNDA_URL đã cấu hình nhưng không có process_instance_id'
    status=e2e_client.get(f'/api/copilot/process/{ticket_id}/status',headers=staff)
    assert status.status_code==200,status.text
    assert status.json().get('process_instance_id')==pid
