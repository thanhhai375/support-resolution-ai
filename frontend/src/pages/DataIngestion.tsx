import { useEffect, useState, type FormEvent } from 'react'
import { Database, FileSpreadsheet, Upload } from 'lucide-react'
import { useAuth } from '../auth/AuthProvider'
import WorkspacePageHeader from '../components/WorkspacePageHeader'
import {
  ingestionFiles, ingestionService, type ImportType, type IngestionFile,
  type QuarantineEntry, type TombstoneRequest, type TombstoneResult, type UploadReport,
} from '../services/ingestionService'

const reasons = {
  SCHEMA_VIOLATION: 'Sai định dạng hoặc vượt giới hạn (ví dụ 8.000 ký tự)',
  MISSING_REQUIRED_FIELD: 'Thiếu khóa hoặc trường bắt buộc',
  STALE_VERSION: 'Phiên bản cũ hoặc lô đến trễ',
  DUPLICATE_KEY: 'Trùng khóa',
  IDENTITY_CONFLICT: 'Xung đột định danh',
  INVALID_PROVENANCE: 'Thông tin nguồn không hợp lệ',
  UNKNOWN: 'Không xác định',
  TOMBSTONE: 'Đánh dấu xóa',
}

const defaultSource = ingestionFiles[0]
const dateTime = new Intl.DateTimeFormat('vi-VN', { dateStyle: 'short', timeStyle: 'short', timeZone: 'Asia/Ho_Chi_Minh' })

function SourceOptions() {
  return <>{ingestionFiles.map(file => <option key={file} value={file}>{file}</option>)}</>
}

function errorMessage(error: unknown) {
  return error instanceof Error ? error.message : 'Không thể kết nối với Ingestion.'
}

export default function DataIngestion() {
  const { token } = useAuth()
  return token ? <IngestionWorkspace key={token} token={token} /> : null
}

function IngestionWorkspace({ token }: { token: string }) {
  const [source, setSource] = useState<IngestionFile>(defaultSource)
  const [reason, setReason] = useState('')
  const [refresh, setRefresh] = useState(0)
  const [rows, setRows] = useState<QuarantineEntry[]>([])
  const [total, setTotal] = useState<number>()
  const [loading, setLoading] = useState(true)
  const [listError, setListError] = useState('')
  const [pending, setPending] = useState<'upload' | 'tombstone' | null>(null)
  const [uploadError, setUploadError] = useState('')
  const [selectedFileName, setSelectedFileName] = useState('')
  const [tombstoneError, setTombstoneError] = useState('')
  const [report, setReport] = useState<UploadReport>()
  const [tombstone, setTombstone] = useState<TombstoneResult>()

  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    setLoading(true)
    setListError('')
    setTotal(undefined)
    void Promise.all([
      ingestionService.quarantine(token, source, reason, signal),
      ingestionService.stats(token, source, signal),
    ]).then(([entries, stats]) => {
      if (signal.aborted) return
      setRows(entries)
      setTotal(stats.total_quarantined)
    }).catch((error: unknown) => {
      if (!signal.aborted) setListError(errorMessage(error))
    }).finally(() => {
      if (!signal.aborted) setLoading(false)
    })
    return () => controller.abort()
  }, [token, source, reason, refresh])

  function refreshLog(file: IngestionFile, reasonFilter: string) {
    setSource(file)
    setReason(reasonFilter)
    setRefresh(value => value + 1)
  }

  async function upload(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (pending) return
    const form = event.currentTarget
    const data = new FormData(form)
    const file = data.get('file')
    setUploadError('')
    if (!(file instanceof File) || !ingestionFiles.some(name => name === file.name)) {
      setUploadError('Chọn tệp có đúng một trong ba tên CSV chuẩn.')
      return
    }
    setPending('upload')
    setReport(undefined)
    try {
      const result = await ingestionService.upload(token, file, data.get('import_type') as ImportType, String(data.get('batch_id')).trim())
      setReport(result)
      refreshLog(result.source_file, '')
      form.reset()
      setSelectedFileName('')
    } catch (error) {
      setUploadError(errorMessage(error))
    } finally {
      setPending(null)
    }
  }

  async function recordTombstone(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (pending) return
    const form = event.currentTarget
    const data = new FormData(form)
    const input: TombstoneRequest = {
      source_file: data.get('source_file') as IngestionFile,
      source_key: String(data.get('source_key')).trim(),
      reason: String(data.get('reason')).trim(),
      authorized_by: String(data.get('authorized_by')).trim(),
      batch_id: String(data.get('batch_id')).trim(),
    }
    setTombstoneError('')
    setTombstone(undefined)
    if (!input.source_key || !input.reason || !input.authorized_by || !input.batch_id) {
      setTombstoneError('Điền đầy đủ khóa nguồn, lý do, người phê duyệt và mã lô.')
      return
    }
    setPending('tombstone')
    try {
      const result = await ingestionService.tombstone(token, input)
      setTombstone(result)
      refreshLog(result.source_file, 'TOMBSTONE')
      form.reset()
    } catch (error) {
      setTombstoneError(errorMessage(error))
    } finally {
      setPending(null)
    }
  }

  return (
    <div className="enterprise-page workspace-page ingestion-page">
      <WorkspacePageHeader
        title="Nạp dữ liệu CSV"
        description="Đối soát từng lô nạp và theo dõi các bản ghi cách ly hoặc đánh dấu xóa."
        icon={Database}
      />
      <section className="panel workspace-filter-panel" aria-labelledby="upload-heading">
        <h2 id="upload-heading">Nạp dữ liệu theo lô</h2>
        <form className="enterprise-form-grid workspace-filter-grid" onSubmit={upload}>
          <div className="ingestion-file-field ticket-field-full">
            <label className="field-label" id="ingestion-file-label" htmlFor="ingestion-file">Tệp CSV</label>
            <div className="ingestion-file-picker">
              <input
                id="ingestion-file" className="ingestion-file-input" type="file" name="file" accept=".csv"
                aria-labelledby="ingestion-file-label" aria-describedby="ingestion-file-status ingestion-filenames"
                required disabled={pending !== null}
                onChange={event => {
                  setSelectedFileName(event.currentTarget.files?.[0]?.name ?? '')
                  setUploadError('')
                }}
              />
              <label className="ingestion-file-target" htmlFor="ingestion-file">
                <span className="enterprise-icon"><FileSpreadsheet size={22} aria-hidden="true" /></span>
                <span className="ingestion-file-status" id="ingestion-file-status" aria-live="polite">
                  {selectedFileName || 'Chưa chọn tệp'}
                </span>
                <span className="secondary-button ingestion-file-action" aria-hidden="true">
                  <Upload size={16} /> {selectedFileName ? 'Đổi tệp' : 'Chọn tệp'}
                </span>
              </label>
            </div>
            <div className="ingestion-file-hint" id="ingestion-filenames">
              <span>Tên tệp hỗ trợ</span>
              <ul>{ingestionFiles.map(file => <li key={file}><code>{file}</code></li>)}</ul>
            </div>
          </div>
          <label className="field-label">
            Chế độ nạp
            <select name="import_type" disabled={pending !== null}>
              <option value="increment">Bổ sung (increment)</option>
              <option value="snapshot">Đồng bộ toàn phần (snapshot)</option>
            </select>
          </label>
          <label className="field-label">
            Mã lô (batch_id)
            <input name="batch_id" placeholder="Để trống để hệ thống cấp mã" disabled={pending !== null} />
          </label>
          <div><button className="primary-button" disabled={pending !== null}>{pending === 'upload' ? 'Đang nạp…' : 'Nạp CSV'}</button></div>
        </form>
        {uploadError && <p role="alert">{uploadError}</p>}
      </section>

      {report && (
        <section className="panel workspace-data-card enterprise-table-card" aria-labelledby="report-heading" aria-live="polite">
          <header className="workspace-card-heading">
            <h2 id="report-heading">Báo cáo đối soát</h2>
            <p className="subtitle">{report.source_file} · Lô <strong>{report.batch_id}</strong> · {report.import_type}</p>
          </header>
            <div className="table-scroll" tabIndex={0} role="region" aria-labelledby="report-heading">
              <table className="enterprise-table" aria-labelledby="report-heading">
                <thead><tr><th>Tổng số dòng</th><th>Hợp lệ</th><th>Đã ghi DB</th><th>Cách ly</th><th>Cách ly đã ghi DB</th><th>Đối soát</th></tr></thead>
                <tbody><tr>
                  <td>{report.total_rows}</td><td>{report.accepted}</td><td>{report.inserted_rows}</td>
                  <td>{report.quarantined}</td><td>{report.quarantined_rows}</td>
                  <td><span className={`enterprise-tag ${report.reconciliation_ok ? 'is-success' : 'kb-outdated'}`}>{report.reconciliation_ok ? 'Đạt' : 'Không đạt'}</span></td>
                </tr></tbody>
              </table>
            </div>
          <div className="workspace-card-heading">
            {!report.db_available && <p role="alert">Cơ sở dữ liệu không khả dụng khi nạp.</p>}
            <p className="subtitle">{report.message}</p>
          </div>
        </section>
      )}

      <section className="panel workspace-data-card enterprise-table-card" aria-labelledby="quarantine-heading">
        <header className="workspace-card-heading">
          <h2 id="quarantine-heading">Nhật ký Quarantine và Tombstone</h2>
          <button type="button" className="secondary-button" onClick={() => setRefresh(value => value + 1)}>Làm mới nhật ký</button>
        </header>
        <div className="enterprise-form-grid workspace-filter-grid ingestion-filters">
          <label className="field-label">
            Lọc theo tệp nguồn
            <select value={source} onChange={event => setSource(event.target.value as IngestionFile)}><SourceOptions /></select>
          </label>
          <label className="field-label">
            Lọc theo lý do
            <select value={reason} onChange={event => setReason(event.target.value)}>
              <option value="">Tất cả lý do</option>
              {Object.entries(reasons).map(([code, label]) => <option key={code} value={code}>{code} · {label}</option>)}
            </select>
          </label>
        </div>
        {loading ? <p className="workspace-card-heading" role="status">Đang tải nhật ký…</p> : listError ? <p className="workspace-card-heading" role="alert">{listError}</p> : (
          <>
            <p className="workspace-card-heading" role="status">Hiển thị {rows.length} bản ghi · Tổng theo tệp {total}</p>
            {rows.length > 0 && (
                <div className="table-scroll" tabIndex={0} role="region" aria-labelledby="quarantine-heading">
                  <table className="enterprise-table" aria-labelledby="quarantine-heading">
                    <thead><tr><th>Thời điểm</th><th>Mã lô</th><th>Dòng CSV</th><th>Khóa nguồn</th><th>Mã lý do</th><th>Chi tiết</th></tr></thead>
                    <tbody>{rows.map((row, index) => (
                      <tr key={`${row.batch_id}-${row.row_index}-${index}`}>
                        <td><time dateTime={row.quarantined_at}>{dateTime.format(new Date(row.quarantined_at))}</time></td>
                        <td>{row.batch_id}</td><td>{row.quarantine_reason === 'TOMBSTONE' ? '—' : row.row_index ?? '—'}</td>
                        <td>{row.source_key || '—'}</td><td>{row.quarantine_reason}</td>
                        <td>{row.tombstone_reason || row.errors?.map(error => error.msg).filter(Boolean).join(' · ') || '—'}
                          {row.authorized_by && <div>Phê duyệt bởi {row.authorized_by}</div>}</td>
                      </tr>
                    ))}</tbody>
                  </table>
                </div>
            )}
          </>
        )}
      </section>

      <section className="panel workspace-filter-panel" aria-labelledby="tombstone-heading">
        <h2 id="tombstone-heading">Ghi nhận đánh dấu xóa (Tombstone)</h2>
        <form className="enterprise-form-grid workspace-filter-grid" onSubmit={recordTombstone}>
          <label className="field-label">Tệp nguồn<select name="source_file" disabled={pending !== null}><SourceOptions /></select></label>
          <label className="field-label">Khóa nguồn<input name="source_key" required disabled={pending !== null} /></label>
          <label className="field-label">Người phê duyệt<input name="authorized_by" required disabled={pending !== null} /></label>
          <label className="field-label">Mã lô gốc<input name="batch_id" required disabled={pending !== null} /></label>
          <label className="field-label ticket-field-full">Lý do xóa<textarea name="reason" required disabled={pending !== null} /></label>
          <div><button className="primary-button" disabled={pending !== null}>{pending === 'tombstone' ? 'Đang ghi nhận…' : 'Ghi Tombstone'}</button></div>
        </form>
        {tombstoneError && <p role="alert">{tombstoneError}</p>}
        {tombstone && <p role="status">
          Đã ghi Tombstone cho <strong>{tombstone.source_key}</strong> trong lô {tombstone.batch_id}.
          {' '}{tombstone.db_persisted ? `Số bản ghi đã vô hiệu hóa trong DB: ${tombstone.deactivated_rows}.` : 'Tombstone được ghi vào nhật ký dự phòng.'}
        </p>}
      </section>
    </div>
  )
}
