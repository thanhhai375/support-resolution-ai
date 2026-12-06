"""Docker-targeted mode for docs/qa/load_test_p95.py, CRM-83.

Stdlib-only; sends real GET/POST HTTP to the already-running Docker backend.
Uses only an authorized staging environment. No secret/JWT is written to a file.
"""
from __future__ import annotations
import collections
from concurrent.futures import ThreadPoolExecutor
import csv
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

TICKETS = [
    'Biến tần SD700 báo lỗi E001 quá dòng khi tăng tốc, cần hướng dẫn kiểm tra',
    'Động cơ SM Series rung mạnh khi chạy ở tốc độ thấp, cần tài liệu bảo trì',
    'Cho xin tài liệu hướng dẫn cài đặt thông số biến tần SD700',
    'Biến tần báo lỗi quá nhiệt sau 2 giờ chạy liên tục, kiểm tra quạt làm mát thế nào',
    'Khách hàng hỏi lịch bảo trì định kỳ cho động cơ SM Series',
    'Mã lỗi E-01 trên biến tần là gì và cách xử lý',
    'Cần hướng dẫn đấu nối cáp điều khiển cho biến tần SD700',
    'Biến tần dừng đột ngột khi tải thay đổi, kiểm tra thông số gia tốc',
    'Tủ điện đang bốc khói, có tia lửa',
    'Máy không cháy, không khói, chỉ xin manual',
]
QUERIES = ['SD700', 'E001', 'quá dòng', 'biến tần', 'bảo trì', 'động cơ', 'SM Series', 'quá nhiệt', 'cài đặt thông số', 'lỗi']


def pct(values, percent):
    if not values:
        return None
    data = sorted(values)
    idx = (len(data)-1)*percent/100
    lo = math.floor(idx); hi = math.ceil(idx)
    return round(data[lo] + (data[hi]-data[lo])*(idx-lo), 2)


def request(base, method, path, token, payload=None, timeout=60):
    headers = {'Accept': 'application/json', 'Authorization': 'Bearer '+token}
    body = None
    if payload is not None:
        body = json.dumps(payload, ensure_ascii=False).encode('utf-8')
        headers['Content-Type'] = 'application/json'
    req = urllib.request.Request(base+path, data=body, headers=headers, method=method)
    start=time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            status=resp.status; text=resp.read(300000).decode('utf-8','replace')
    except urllib.error.HTTPError as exc:
        status=exc.code; text=exc.read(5000).decode('utf-8','replace')
    except (OSError, TimeoutError) as exc:
        return {'status': None, 'ms': round(1000*(time.perf_counter()-start), 2), 'error_type':type(exc).__name__}
    try:
        data=json.loads(text)
    except (ValueError, TypeError):
        data={}
    return {'status':status, 'ms':round(1000*(time.perf_counter()-start),2),
            'citations':len(data.get('citations') or []) if isinstance(data,dict) else 0,
            'hazard':bool(data.get('is_hazard_escalated')) if isinstance(data,dict) else False,
            'error_type':'' if status==200 else 'HTTP_'+str(status)}


def seed_token():
    snippet = '''import json,urllib.request
from app.core.config import settings
payload=json.dumps({'email':settings.seed_admin_email,'password':settings.seed_admin_password}).encode()
req=urllib.request.Request('http://127.0.0.1:8000/api/auth/login',data=payload,headers={'Content-Type':'application/json'},method='POST')
with urllib.request.urlopen(req,timeout=15) as r: print(json.load(r)['access_token'])'''
    r=subprocess.run(['docker','compose','exec','-T','backend','python','-c',snippet],
                     capture_output=True,text=True,timeout=35)
    if r.returncode or not r.stdout.strip():
        raise RuntimeError('Không đăng nhập được bằng cấu hình ADMIN trong container; không tiếp tục load test')
    return r.stdout.strip()


def login_accounts(base, path):
    p=Path(path)
    if not p.exists():
        raise RuntimeError('Không thấy file 5 tài khoản kiểm thử')
    accounts=json.loads(p.read_text(encoding='utf-8'))
    if not isinstance(accounts,list) or len(accounts)!=5:
        raise RuntimeError('File tài khoản phải chứa đúng 5 mục email/password')
    emails=[x['email'].lower() for x in accounts]
    if len(set(emails))!=5:
        raise RuntimeError('Cần 5 tài khoản khác nhau để chứng minh 5 người dùng độc lập')
    tokens=[]
    for a in accounts:
        req=urllib.request.Request(base+'/api/auth/login',method='POST',
            data=json.dumps({'email':a['email'],'password':a['password']}).encode(),
            headers={'Content-Type':'application/json'})
        with urllib.request.urlopen(req,timeout=15) as resp:
            tokens.append(json.load(resp)['access_token'])
    return tokens


def db_count(ticket_id):
    query="SELECT COUNT(*) FROM copilot_packages WHERE ticket_id='"+ticket_id+"';"
    cmd=['docker','compose','exec','-T','db','sh','-c',
         'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc "$1"', 'sh',query]
    try:
        r=subprocess.run(cmd, capture_output=True, text=True, timeout=25)
        if r.returncode==0:
            match=re.search(r'^\s*(\d+)\s*$',r.stdout,re.M)
            return int(match.group(1)) if match else None
    except (OSError, subprocess.TimeoutExpired):
        pass
    return None


def run_external(args):
    p=urllib.parse.urlparse(args.external_base_url)
    if p.scheme!='http' or p.hostname not in ('localhost','127.0.0.1'):
        raise SystemExit('Chỉ kết nối Backend Docker qua localhost trong môi trường staging của nhóm')
    if args.requests != 100 or args.users != 5:
        raise SystemExit('CRM-83 yêu cầu chính xác --requests 100 --users 5')
    try:
        tid=str(uuid.UUID(args.ticket_id))
    except (ValueError, TypeError):
        raise SystemExit('--ticket-id phải là UUID ticket thử nghiệm có thật')
    base=args.external_base_url.rstrip('/')
    if args.accounts_file:
        tokens=login_accounts(base,args.accounts_file)
    else:
        tokens=[seed_token()]
    before=db_count(tid)
    print('CRM83 START: docker backend, 100 requests, 5 concurrent workers, ticket='+tid,flush=True)
    print('DISTINCT_AUTHENTICATED_USERS:',len(tokens), '(5 là yêu cầu đầy đủ của RFP)',flush=True)
    work=[]
    for i in range(args.requests):
        if i%2==0:
            work.append(('search',i//2))
        else:
            work.append(('analyze',i//2))
    def one(task):
        idx,(kind,n)=task; token=tokens[idx%len(tokens)]
        if kind=='search':
            path='/api/knowledge/passages?q='+urllib.parse.quote(QUERIES[n%len(QUERIES)])+'&size=10'
            obs=request(base,'GET',path,token)
        else:
            obs=request(base,'POST','/api/copilot/analyze',token,
                        {'ticket_description':TICKETS[n%len(TICKETS)],'ticket_id':tid,'limit':5})
        return {'index':idx+1,'kind':kind,'worker':idx%args.users,**obs}
    start=time.perf_counter()
    with ThreadPoolExecutor(max_workers=args.users) as pool:
        raw=list(pool.map(one, enumerate(work)))
    elapsed=round(time.perf_counter()-start,3)
    after=db_count(tid)
    all_ms=[x['ms'] for x in raw]; good=[x for x in raw if x['status']==200]
    summary={
        'test':'CRM83_docs_qa_load_test_p95_docker','executed_at':datetime.now(timezone.utc).isoformat(),
        'ticket_id':tid,'requests':len(raw),'concurrent_workers':args.users,
        'distinct_authenticated_user_count':len(tokens),
        'endpoint_mix':{'analyze':50,'search':50},
        'http_200':len(good),'errors':len(raw)-len(good),
        'error_rate':round((len(raw)-len(good))/len(raw),4),
        'p95_ms_all_attempts':pct(all_ms,95),
        'p95_ms_http_200_only':pct([x['ms'] for x in good],95),
        'p95_ms_analyze':pct([x['ms'] for x in raw if x['kind']=='analyze'],95),
        'p95_ms_search':pct([x['ms'] for x in raw if x['kind']=='search'],95),
        'duration_sec':elapsed,'db_count_before':before,'db_count_after':after,
        'db_delta':None if before is None or after is None else after-before,
        'db_write_verified_at_least_once':before is not None and after is not None and after>before,
        'ai_provider_called_verified':False,
        'release_ready':False,
        'limitations':'Five concurrent workers not equivalent to five distinct accounts unless --accounts-file is supplied. DB delta proves writes but not one write per request; no AI provider verification.'
    }
    out=Path(args.out)
    out.mkdir(parents=True,exist_ok=True)
    (out/'crm83_docker_load_summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
    with (out/'crm83_docker_load_raw.csv').open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(raw[0]));writer.writeheader();writer.writerows(raw)
    print('RESULT: '+json.dumps(summary,ensure_ascii=False,indent=2),flush=True)
    print('EVIDENCE SAVED:',out,flush=True)
