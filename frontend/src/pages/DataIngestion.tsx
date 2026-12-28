import { useSettings, useTranslate } from '../preferences/settings'
import { useEffect, useState, type FormEvent } from 'react'
import { CheckCircle2, Database, FileSpreadsheet, TriangleAlert, Upload } from 'lucide-react'
import { useAuth } from '../auth/AuthProvider'
import WorkspacePageHeader from '../components/WorkspacePageHeader'
import { useDashboardSummary } from '../context/DashboardSummaryProvider'
import {
  ingestionFiles, ingestionService, normalizeIngestionFileName, IngestionError, type IngestionIssue, type ImportType, type IngestionFile,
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

function formatFinishedAt(value: UploadReport['finished_at'], english: boolean) {
  if (typeof value !== 'string' || !value.trim()) return '—'
  const date = new Date(value)
  if (!Number.isFinite(date.getTime())) return '—'
  return new Intl.DateTimeFormat(english ? 'en-GB' : 'vi-VN', {
    dateStyle: 'short', timeStyle: 'medium', timeZone: 'Asia/Ho_Chi_Minh',
  }).format(date)
}

function SourceOptions() {
  return <>{ingestionFiles.map(file => <option key={file} value={file}>{file}</option>)}</>
}

type PageError = string | IngestionError

function errorMessage(error: unknown): PageError {
  return error instanceof IngestionError ? error : new IngestionError(null)
}

const httpMessages: Record<number, [string, string]> = {
  400: ['Yêu cầu không hợp lệ.', 'Invalid request.'],
  401: ['Vui lòng đăng nhập lại.', 'Please sign in again.'],
  403: ['Bạn không có quyền thực hiện thao tác này.', 'Permission denied.'],
  404: ['Không tìm thấy tài nguyên yêu cầu.', 'Requested resource not found.'],
  409: ['Dữ liệu bị xung đột.', 'Data conflict.'],
  413: ['Tệp vượt quá dung lượng cho phép.', 'File too large.'],
  415: ['Định dạng tệp không được hỗ trợ.', 'Unsupported file format.'],
  422: ['Dữ liệu chưa đúng yêu cầu.', 'Validation failed.'],
  429: ['Quá nhiều yêu cầu. Vui lòng thử lại sau.', 'Too many requests. Please try again later.'],
  500: ['Máy chủ gặp lỗi khi xử lý dữ liệu.', 'Internal server error.'],
  502: ['Phản hồi từ máy chủ không hợp lệ.', 'Bad gateway.'],
  503: ['Dịch vụ tạm thời không khả dụng.', 'Service unavailable.'],
  504: ['Máy chủ phản hồi quá chậm.', 'Gateway timeout.'],
}

const validationMessages: Record<string, string> = {
  missing: 'Thiếu trường bắt buộc.',
  'value_error.missing': 'Thiếu trường bắt buộc.',
  string_type: 'Giá trị phải là chuỗi ký tự.',
  int_type: 'Giá trị phải là số nguyên.',
  int_parsing: 'Không thể chuyển giá trị thành số nguyên.',
  float_parsing: 'Không thể chuyển giá trị thành số.',
  bool_parsing: 'Giá trị phải là đúng hoặc sai (true/false).',
  datetime_from_date_parsing: 'Ngày giờ không hợp lệ.',
  date_from_datetime_parsing: 'Ngày không hợp lệ.',
  extra_forbidden: 'Trường này không được phép xuất hiện.',
  json_invalid: 'Dữ liệu JSON không hợp lệ.',
}

function vietnameseDetail(message: string, type?: string) {
  const text = message.replace(/^Value error, /i, '')
  if (/^(Could not validate credentials|Not authenticated)$/i.test(text)) return 'Không thể xác thực phiên đăng nhập.'
  if (text === 'Forbidden: insufficient permissions') return 'Tài khoản không đủ quyền.'
  if (text === 'Authoritative authorization service unavailable; failing closed') return 'Không thể kiểm tra quyền truy cập nên yêu cầu đã bị từ chối.'
  if (text === 'Internal Server Error') return 'Lỗi nội bộ máy chủ.'
  if (text === 'Not Found') return 'Không tìm thấy tài nguyên.'
  if (/^(schema violation|schema validation failed|invalid schema)$/i.test(text)) return 'Dữ liệu không đúng cấu trúc yêu cầu.'
  if (/^Field required$/i.test(text)) return validationMessages.missing
  if (/^Unrecogni[sz]ed file name /i.test(text)) {
    return text.replace(/^Unrecogni[sz]ed file name /i, 'Tên tệp không được hỗ trợ ').replace('Expected one of:', 'Tên tệp hợp lệ gồm')
  }
  if (/^(invalid|malformed|unsupported) csv( format| file)?\.?$/i.test(text)) return 'Định dạng CSV không hợp lệ. Hãy kiểm tra tiêu đề cột và nội dung tệp.'
  if (/^Exact duplicate row within same batch/.test(text)) return 'Dòng trùng hoàn toàn trong cùng lô (DAT 02).'
  if (text.startsWith('approved link must have confirmed_by')) return 'Liên kết đã duyệt cần người xác nhận (confirmed_by, DAT 03).'
  if (text.startsWith('auto_inference links')) return 'Liên kết auto_inference cần được xác nhận thủ công trước khi duyệt (DAT 03).'
  if (text.startsWith('superseded passage')) return 'Đoạn đã được thay thế phải có supersession_link (DAT 04).'

  const rules: [RegExp, string][] = [
    [/^(?:invalid|malformed|unsupported) csv(?: format| file)?: (.+)$/i, 'Định dạng CSV không hợp lệ · $1'],
    [/^Missing (?:required )?columns?: (.+)$/i, 'Thiếu cột bắt buộc · $1'],
    [/^Schema validation failed: (.+)$/i, 'Dữ liệu không đúng cấu trúc yêu cầu · $1'],
    [/^DAT 02: incoming record_version=(\d+) is older than accepted version=(\d+)\..*$/, 'DAT 02 · Không ghi đè vì record_version=$1 cũ hơn phiên bản đã nhận ($2).'],
    [/^(\w+) must be one of (.+)$/, '$1 phải thuộc tập giá trị $2'],
    [/^event_author_role (.+) not in approved roles (.+)$/, 'event_author_role $1 không thuộc các vai trò được phép $2'],
    [/^(\w+) contains unknown roles: (.+)$/, '$1 chứa vai trò không xác định $2'],
    [/^is_approved=true requires (\w+) \(DAT 04\)$/, 'Khi is_approved=true phải có $1 (DAT 04).'],
    [/^String should have at most (\d+) characters?$/, 'Độ dài tối đa là $1 ký tự.'],
    [/^String should have at least (\d+) characters?$/, 'Độ dài tối thiểu là $1 ký tự.'],
    [/^Input should be greater than or equal to (.+)$/, 'Giá trị phải lớn hơn hoặc bằng $1.'],
    [/^Input should be less than or equal to (.+)$/, 'Giá trị phải nhỏ hơn hoặc bằng $1.'],
    [/^Input should be ('.+)$/, 'Giá trị hợp lệ gồm $1.'],
  ]
  for (const [pattern, replacement] of rules) {
    if (pattern.test(text)) return text.replace(pattern, replacement).replace(', got ', ', đã nhận ').replace("' or '", "' hoặc '")
  }
  return type && Object.prototype.hasOwnProperty.call(validationMessages, type) ? validationMessages[type] : undefined
}

function IssueDetail({ issue, english }: { issue: IngestionIssue | string; english: boolean }) {
  const item = typeof issue === 'string' ? { message: issue } : issue
  const message = item.msg ?? item.message ?? ''
  const field = item.field || item.loc?.join('.')
  const code = [item.code ?? item.error_code, item.type, !english && message.length <= 120 && /^[A-Z][A-Z0-9_]+$/.test(message) ? message : null]
    .filter(value => value != null).join(' · ')
  const translated = english ? message : vietnameseDetail(message, item.type)
  const description = translated || (english ? 'Unable to process the data.' : 'Không thể xử lý dữ liệu.')
  const long = description.length > 120
  const showOriginal = message && message !== translated && code !== message
  return <>
    {field && <code>{field} </code>}
    {long ? `${Array.from(description).slice(0, 100).join('')}…` : description}
    {code && <code> [{code}]</code>}
    {(long || showOriginal) && <details>
      <summary>{english ? 'Technical details' : 'Chi tiết kỹ thuật'}</summary>
      {long && <div className="ingestion-detail">{description}</div>}
      {showOriginal && <div className="ingestion-detail">{message}</div>}
    </details>}
  </>
}

function ErrorNotice({ error }: { error: PageError }) {
  const t = useTranslate()
  const english = useSettings().language === 'en'
  if (typeof error === 'string') return <p role="alert">{t(error)}</p>
  const { status, issues, code } = error
  if (status === null) return <p role="alert">{english ? 'Cannot connect to the server. Check your connection.' : 'Không thể kết nối với máy chủ. Vui lòng kiểm tra kết nối mạng.'}</p>
  const label = httpMessages[status]?.[english ? 1 : 0] ??
    (english ? 'The request could not be completed.' : 'Không thể hoàn tất yêu cầu.')
  return <div role="alert">
    {label} (HTTP {status}{code != null && ` · ${code}`})
    {issues.map((issue, index) => <div key={index}><IssueDetail issue={issue} english={english} /></div>)}
  </div>
}

function uploadMessage(report: UploadReport, english: boolean) {
  const { accepted, inserted_rows, quarantined } = report
  return english
    ? `Import complete. ${accepted} accepted (${inserted_rows} written to the database), ${quarantined} quarantined.`
    : `Nạp dữ liệu hoàn tất. ${accepted} dòng hợp lệ (${inserted_rows} dòng đã ghi vào CSDL), ${quarantined} dòng bị cách ly.`
}

export default function DataIngestion() {
  const { token } = useAuth()
  return token ? <IngestionWorkspace key={token} token={token} /> : null
}

function IngestionWorkspace({ token }: { token: string }) {
  const t = useTranslate()
  const english = useSettings().language === 'en'
  const { refresh: refreshDashboardSummary } = useDashboardSummary()
  const [source, setSource] = useState<IngestionFile>(defaultSource)
  const [reason, setReason] = useState('')
  const [refresh, setRefresh] = useState(0)
  const [rows, setRows] = useState<QuarantineEntry[]>([])
  const [total, setTotal] = useState<number>()
  const [loading, setLoading] = useState(true)
  const [listError, setListError] = useState<PageError>('')
  const [pending, setPending] = useState<'upload' | 'tombstone' | null>(null)
  const [uploadError, setUploadError] = useState<PageError>('')
  const [selectedFileName, setSelectedFileName] = useState('')
  const [tombstoneError, setTombstoneError] = useState<PageError>('')
  const [report, setReport] = useState<UploadReport>()
  const hasWriteErrors = report?.message?.includes('DB write errors:')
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
    if (!(file instanceof File) || !normalizeIngestionFileName(file.name)) {
      setUploadError('Chọn một trong ba tệp CSV được hỗ trợ. Tên tệp có thể có hậu tố như (1).')
      return
    }
    setPending('upload')
    setReport(undefined)
    try {
      const result = await ingestionService.upload(token, file, data.get('import_type') as ImportType, String(data.get('batch_id')).trim())
      setReport(result)
      refreshLog(result.source_file, '')
      if (result.db_available) refreshDashboardSummary()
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
        title={t("Nạp dữ liệu CSV")}
        description={t("Đối soát từng lô nạp và theo dõi các bản ghi cách ly hoặc đánh dấu xóa.")}
        icon={Database}
      />
      <section className="panel workspace-filter-panel" aria-labelledby="upload-heading">
        <h2 id="upload-heading">{t("Nạp dữ liệu theo lô")}</h2>
        <form className="enterprise-form-grid workspace-filter-grid" onSubmit={upload} aria-busy={pending === 'upload'}>
          <div className="ingestion-file-field ticket-field-full">
            <label className="field-label" id="ingestion-file-label" htmlFor="ingestion-file">{t("Tệp CSV")}</label>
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
                  {selectedFileName || t('Chưa chọn tệp')}
                </span>
                <span className="secondary-button ingestion-file-action" aria-hidden="true">
                  <Upload size={16} /> {selectedFileName ? t('Đổi tệp') : t('Chọn tệp')}
                </span>
              </label>
            </div>
            <div className="ingestion-file-hint" id="ingestion-filenames">
              <span>{t("Tên tệp hỗ trợ")}</span>
              <ul>{ingestionFiles.map(file => <li key={file}><code>{file}</code></li>)}</ul>
            </div>
          </div>
          <label className="field-label">
            {t("Chế độ nạp")}
            <select name="import_type" disabled={pending !== null}>
              <option value="increment">{t("Bổ sung (increment)")}</option>
              <option value="snapshot">{t("Đồng bộ toàn phần (snapshot)")}</option>
            </select>
          </label>
          <label className="field-label">
            {t("Mã lô (batch_id)")}
            <input name="batch_id" placeholder={t("Để trống để hệ thống cấp mã")} disabled={pending !== null} />
          </label>
          <div><button className="primary-button" disabled={pending !== null}>{pending === 'upload' ? t('Đang nạp…') : t('Nạp CSV')}</button></div>
        </form>
        {pending === 'upload' && <p className="ingestion-notice" role="status">{t('Đang nạp…')} {selectedFileName}</p>}
        {uploadError && <ErrorNotice error={uploadError} />}
      </section>

      {report && (
        <section className="panel workspace-data-card enterprise-table-card" aria-labelledby="report-heading" aria-live="polite">
          <header className="workspace-card-heading">
            <h2 id="report-heading">{t("Báo cáo đối soát")}</h2>
            <div>
              <p className="subtitle">{report.source_file} {t("· Lô")} <strong>{report.batch_id}</strong> · {report.import_type}</p>
              <p className="subtitle">{t("Thời điểm hoàn tất")} (UTC+7) · {formatFinishedAt(report.finished_at, english)}</p>
            </div>
          </header>
          <dl className="workspace-metric-grid ingestion-metrics" aria-labelledby="report-heading">
            <div className="panel workspace-metric">
              <dt><span className="enterprise-icon"><FileSpreadsheet size={20} aria-hidden /></span>{english ? 'Total rows' : 'Tổng dòng'}</dt>
              <dd>{report.total_rows}</dd>
            </div>
            <div className="panel workspace-metric">
              <dt><span className="enterprise-icon ingestion-valid"><CheckCircle2 size={20} aria-hidden /></span>{t("Hợp lệ")}</dt>
              <dd>{report.accepted}</dd>
            </div>
            <div className="panel workspace-metric">
              <dt><span className="enterprise-icon ingestion-quarantined"><TriangleAlert size={20} aria-hidden /></span>{t("Cách ly")}</dt>
              <dd>{report.quarantined}</dd>
            </div>
          </dl>
            <div className="table-scroll" tabIndex={0} role="region" aria-labelledby="report-heading">
              <table className="enterprise-table" aria-labelledby="report-heading">
                <thead><tr><th>{t("Tổng số dòng")}</th><th>{t("Hợp lệ")}</th><th>{english ? t("Đã ghi DB") : "Đã ghi vào CSDL"}</th><th>{t("Cách ly")}</th><th>{english ? t("Cách ly đã ghi DB") : "Dòng cách ly đã ghi vào CSDL"}</th><th>{t("Đối soát")}</th></tr></thead>
                <tbody><tr>
                  <td>{report.total_rows}</td><td>{report.accepted}</td><td>{report.inserted_rows}</td>
                  <td>{report.quarantined}</td><td>{report.quarantined_rows}</td>
                  <td><span className={`enterprise-tag ${report.reconciliation_ok ? 'ingestion-valid' : 'ingestion-failed'}`}>{report.reconciliation_ok ? t('Đạt') : t('Không đạt')}</span></td>
                </tr></tbody>
              </table>
            </div>
          <div className="ingestion-feedback">
            <p className="ingestion-notice" data-success={report.db_available && report.reconciliation_ok && !hasWriteErrors}>
              {uploadMessage(report, english)}
            </p>
            {!report.db_available && <p role="alert">{t("Cơ sở dữ liệu không khả dụng khi nạp.")}</p>}
            {!report.reconciliation_ok && <p role="alert">{english ? 'Reconciliation failed (DAT 02).' : 'Đối soát không đạt (DAT 02).'}</p>}
            {hasWriteErrors && (
              <details className="ingestion-failed">
                <summary>{english ? 'Database write errors' : 'Lỗi ghi vào CSDL'}</summary>
                <div className="ingestion-detail">{report.message.split('DB write errors:').slice(1).join('DB write errors:')}</div>
              </details>
            )}
          </div>
        </section>
      )}

      <section className="panel workspace-data-card enterprise-table-card" aria-labelledby="quarantine-heading">
        <header className="workspace-card-heading">
          <h2 id="quarantine-heading">{english ? 'Quarantine and tombstone log' : 'Nhật ký cách ly và đánh dấu xóa'}</h2>
          <button type="button" className="secondary-button" onClick={() => setRefresh(value => value + 1)}>{t("Làm mới nhật ký")}</button>
        </header>
        <div className="enterprise-form-grid workspace-filter-grid ingestion-filters">
          <label className="field-label">
            {t("Lọc theo tệp nguồn")}
            <select value={source} onChange={event => setSource(event.target.value as IngestionFile)}><SourceOptions /></select>
          </label>
          <label className="field-label">
            {t("Lọc theo lý do")}
            <select value={reason} onChange={event => setReason(event.target.value)}>
              <option value="">{t("Tất cả lý do")}</option>
              {Object.entries(reasons).map(([code, label]) => <option key={code} value={code}>{code} · {t(label)}</option>)}
            </select>
          </label>
        </div>
        {loading ? <div className="ingestion-feedback"><p className="ingestion-notice" role="status">{t("Đang tải nhật ký…")}</p></div> : listError ? <div className="ingestion-feedback"><ErrorNotice error={listError} /></div> : (
          <>
            <p className="workspace-card-heading" role="status">{t("Hiển thị")} {rows.length} {t("bản ghi · Tổng theo tệp")} {total}</p>
            {rows.length > 0 && (
                <div className="table-scroll" tabIndex={0} role="region" aria-labelledby="quarantine-heading">
                  <table className="enterprise-table ingestion-log" aria-labelledby="quarantine-heading">
                    <thead><tr><th>{t("Thời điểm")}</th><th>{t("Mã lô")}</th><th>{t("Dòng CSV")}</th><th>{t("Khóa nguồn")}</th><th>{t("Mã lý do")}</th><th>{t("Chi tiết")}</th></tr></thead>
                    <tbody>{rows.map((row, index) => (
                      <tr key={`${row.batch_id}-${row.row_index}-${index}`}>
                        <td><time dateTime={row.quarantined_at}>{dateTime.format(new Date(row.quarantined_at))}</time></td>
                        <td>{row.batch_id}</td><td>{row.quarantine_reason === 'TOMBSTONE' ? '—' : row.row_index ?? '—'}</td>
                        <td>{row.source_key || '—'}</td><td>{t(Object.prototype.hasOwnProperty.call(reasons, row.quarantine_reason)
                          ? reasons[row.quarantine_reason as keyof typeof reasons] : reasons.UNKNOWN)} ({row.quarantine_reason})</td>
                        <td>{row.tombstone_reason ? (row.tombstone_reason.length > 120
                          ? <details><summary>{t("Chi tiết")}</summary><div className="ingestion-detail">{row.tombstone_reason}</div></details>
                          : row.tombstone_reason) : (row.errors?.length
                          ? row.errors.map((issue, index) => <div key={index}><IssueDetail issue={issue} english={english} /></div>)
                          : '—')}
                          {row.authorized_by && <div>{t("Phê duyệt bởi")} {row.authorized_by}</div>}</td>
                      </tr>
                    ))}</tbody>
                  </table>
                </div>
            )}
          </>
        )}
      </section>

      <section className="panel workspace-filter-panel" aria-labelledby="tombstone-heading">
        <h2 id="tombstone-heading">{t("Ghi nhận đánh dấu xóa (Tombstone)")}</h2>
        <form className="enterprise-form-grid workspace-filter-grid" onSubmit={recordTombstone}>
          <label className="field-label">{t("Tệp nguồn")}<select name="source_file" disabled={pending !== null}><SourceOptions /></select></label>
          <label className="field-label">{t("Khóa nguồn")}<input name="source_key" required disabled={pending !== null} /></label>
          <label className="field-label">{t("Người phê duyệt")}<input name="authorized_by" required disabled={pending !== null} /></label>
          <label className="field-label">{t("Mã lô gốc")}<input name="batch_id" required disabled={pending !== null} /></label>
          <label className="field-label ticket-field-full">{t("Lý do xóa")}<textarea name="reason" required disabled={pending !== null} /></label>
          <div><button className="primary-button" disabled={pending !== null}>{pending === 'tombstone' ? t('Đang ghi nhận…') : english ? 'Record tombstone' : 'Ghi nhận đánh dấu xóa'}</button></div>
        </form>
        {pending === 'tombstone' && <p className="ingestion-notice" role="status">{t('Đang ghi nhận…')}</p>}
        {tombstoneError && <ErrorNotice error={tombstoneError} />}
        {tombstone && <p className="ingestion-notice" data-success={tombstone.db_persisted} role="status">
          {english ? 'Tombstone recorded for' : 'Đã ghi nhận đánh dấu xóa cho'} <strong>{tombstone.source_key}</strong> {t("trong lô")} {tombstone.batch_id}.
          {' '}{tombstone.db_persisted
            ? `${english ? 'Records deactivated in the database' : 'Số bản ghi đã vô hiệu hóa trong CSDL'}: ${tombstone.deactivated_rows}.`
            : english ? 'Tombstone written to fallback log.' : 'Đã lưu dấu xóa vào nhật ký dự phòng.'}
        </p>}
      </section>
    </div>
  )
}
