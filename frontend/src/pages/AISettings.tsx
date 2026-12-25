import { useSettings, useTranslate } from '../preferences/settings'
import { useCallback, useEffect, useState } from 'react'
import { useBeforeUnload, useBlocker } from 'react-router-dom'
import { AlertCircle, ArrowDownToLine, ArrowUpFromLine, Bot, CheckCircle2, Gauge, Info, LockKeyhole, RotateCcw, Save, ShieldCheck, Sparkles, Tags } from 'lucide-react'
import { useAuth } from '../auth/AuthProvider'
import WorkspacePageHeader from '../components/WorkspacePageHeader'
import WorkspaceState from '../components/WorkspaceState'
import { isCopilotDemo } from '../services/copilotService'
import {
  downloadExitExportZip, getAiKillSwitch, getCopilotBudget, updateAiKillSwitch,
  type AiKillSwitchState, type CopilotBudget,
} from '../services/adminService'

interface AIConfig {
  safetyChecker: boolean
  intentModel: string
  confidenceThreshold: number
}

const STORAGE_KEY = 'support-ai-settings-demo-v1'

const defaultConfig: AIConfig = {
  safetyChecker: true,
  intentModel: 'default',
  confidenceThreshold: 75,
}

const safeKeywords = [
  'Quá nhiệt',
  'Cháy',
  'Tia lửa',
  'Rò điện',
  'Khói',
  'Mùi khét',
]

function loadConfig(): AIConfig {
  try {
    const saved = localStorage.getItem(STORAGE_KEY)
    if (!saved) return { ...defaultConfig }

    const parsed: unknown = JSON.parse(saved)

    if (typeof parsed !== 'object' || parsed === null) {
      return { ...defaultConfig }
    }

    const data = parsed as Record<string, unknown>

    return {
      safetyChecker:
        typeof data.safetyChecker === 'boolean'
          ? data.safetyChecker
          : defaultConfig.safetyChecker,

      intentModel:
        data.intentModel === 'default' ||
        data.intentModel === 'enhanced'
          ? data.intentModel
          : defaultConfig.intentModel,

      confidenceThreshold:
        typeof data.confidenceThreshold === 'number' &&
        Number.isFinite(data.confidenceThreshold)
          ? Math.max(0, Math.min(100, data.confidenceThreshold))
          : defaultConfig.confidenceThreshold,
    }
  } catch {
    return { ...defaultConfig }
  }
}

export default function AISettings() {
  const { token } = useAuth()
  return isCopilotDemo(token) ? <DemoAISettings /> : <ServerAISettings key={token} token={token} />
}

type ServerPolicy = { model_version?: string; max_input_tokens?: number; max_output_tokens?: number }

function formatTokenLimit(limit: number | undefined) {
  return typeof limit === 'number' && Number.isFinite(limit) ? limit.toLocaleString('vi-VN') : '—'
}

function ServerAISettings({ token }: { token: string | null }) {
  const t = useTranslate()
  const { role } = useAuth()
  const [policy, setPolicy] = useState<ServerPolicy | null>(null)
  const [error, setError] = useState('')
  const [attempt, setAttempt] = useState(0)
  useEffect(() => {
    if (!token) return
    const controller = new AbortController()
    const base = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/$/, '')
    fetch(`${base}/api/copilot/settings`, {
      headers: { Authorization: `Bearer ${token}` },
      signal: AbortSignal.any([controller.signal, AbortSignal.timeout(15000)]),
    }).then(async response => {
      if (!response.ok) throw new Error(`Không thể tải cấu hình (HTTP ${response.status}).`)
      const value: ServerPolicy = await response.json()
      if (!value || typeof value !== 'object' || Array.isArray(value)) {
        throw new Error('Phản hồi cấu hình từ máy chủ không hợp lệ.')
      }
      if (!controller.signal.aborted) setPolicy(value)
    }).catch((cause: unknown) => {
      if (!controller.signal.aborted) setError(cause instanceof Error ? cause.message : 'Không thể tải cấu hình.')
    })
    return () => controller.abort()
  }, [token, attempt])

  const loading = Boolean(token) && !policy && !error
  const loadError = token ? error : 'Vui lòng đăng nhập để xem cấu hình.'
  const modelVersion = typeof policy?.model_version === 'string' ? policy.model_version.trim() : ''

  return (
    <div className="enterprise-page enterprise-settings workspace-page">
      <WorkspacePageHeader title={t("Cài đặt AI")} description={t("Xem cấu hình Copilot trên máy chủ.")} icon={Sparkles}
        action={role !== 'ADMIN' && <span className="enterprise-tag"><LockKeyhole size={16} aria-hidden="true" /> {t("Chỉ đọc")}</span>} />

      {loading && <span className="sr-only" role="status">{t("Đang tải cấu hình Copilot…")}</span>}
      {loadError && (
        <WorkspaceState status="error" title={t("Không tải được cấu hình Copilot")} description={t(loadError)} compact>
          {token && <button type="button" className="secondary-button" onClick={() => {
            setError('')
            setAttempt(current => current + 1)
          }}><RotateCcw size={16} aria-hidden="true" /> {t("Thử lại")}</button>}
        </WorkspaceState>
      )}

      <div className="ai-policy-layout">
        <section className="panel enterprise-settings-card" aria-labelledby="ai-policy-title" aria-busy={loading}>
          <div className="enterprise-settings-heading">
            <span className="enterprise-icon"><Bot size={22} aria-hidden="true" /></span>
            <div><h2 id="ai-policy-title">{t("Mô hình và giới hạn token")}</h2><p className="subtitle">{t("Cấu hình đang áp dụng trên máy chủ")}</p></div>
          </div>
          <dl className="ai-policy-values">
            <div><dt>{t("Mô hình Copilot")}</dt><dd>{modelVersion || '—'}</dd></div>
            <div><dt><ArrowDownToLine size={16} aria-hidden="true" /> {t("Giới hạn token đầu vào")}</dt><dd>{formatTokenLimit(policy?.max_input_tokens)}</dd></div>
            <div><dt><ArrowUpFromLine size={16} aria-hidden="true" /> {t("Giới hạn token đầu ra")}</dt><dd>{formatTokenLimit(policy?.max_output_tokens)}</dd></div>
          </dl>
        </section>
        <section className="panel enterprise-settings-card" aria-labelledby="server-ai-safety-title">
            <div className="enterprise-settings-heading">
              <span className="enterprise-icon"><ShieldCheck size={22} aria-hidden="true" /></span>
              <h2 id="server-ai-safety-title">{t("Kiểm tra an toàn")}</h2>
            </div>
            <div className="enterprise-setting">
              <h3>{t("Trạng thái bộ kiểm tra an toàn")}</h3>
              <p className="subtitle">{t("Chưa có dữ liệu")}</p>
            </div>
            <div className="enterprise-setting">
              <h3 className="enterprise-icon-title"><Tags size={17} aria-hidden="true" /> {t("Từ khóa cảnh báo")}</h3>
              <p className="subtitle">{t("Chưa có dữ liệu")}</p>
            </div>
        </section>

        <section className="panel enterprise-settings-card" aria-labelledby="server-ai-routing-title">
            <div className="enterprise-settings-heading">
              <span className="enterprise-icon"><Bot size={22} aria-hidden="true" /></span>
              <h2 id="server-ai-routing-title">{t("Phân loại yêu cầu")}</h2>
            </div>
            <div className="enterprise-setting">
              <h3>{t("Mô hình phân loại")}</h3>
              <p className="subtitle">{t("Chưa có dữ liệu")}</p>
            </div>
            <div className="enterprise-setting">
              <h3 className="enterprise-icon-title"><Gauge size={17} aria-hidden="true" /> {t("Ngưỡng độ tin cậy")}</h3>
              <p className="subtitle">{t("Chưa có dữ liệu")}</p>
            </div>
        </section>
      </div>
      {token && (role === 'ADMIN' || role === 'MANAGER') && (
        <div className="enterprise-settings-grid">
          <BudgetPanel token={token} />
          <KillSwitchPanel token={token} isAdmin={role === 'ADMIN'} />
          {role === 'ADMIN' && <ExitExportPanel token={token} />}
        </div>
      )}
    </div>
  )
}

function errorMessage(cause: unknown) {
  return cause instanceof Error ? cause.message : 'Không thể hoàn tất yêu cầu.'
}

function BudgetUsage({ label, used, cap }: { label: string; used: number; cap: number }) {
  const locale = useSettings().language === 'en' ? 'en-GB' : 'vi-VN'
  const ratio = cap > 0 ? used / cap : null
  const tone = cap === 0 ? (used > 0 ? 'limit' : undefined)
    : used >= cap ? 'limit' : used / cap >= 0.8 ? 'warning' : 'normal'
  const width = ratio === null ? (used > 0 ? 100 : 0) : Math.min(100, ratio * 100)
  const rounded = ratio === null ? null : Math.round(ratio * 1000) / 10
  const percent = rounded === null ? '—'
    : rounded === 0 && used > 0 ? `<${(0.1).toLocaleString(locale)}%`
    : rounded === 80 && tone === 'normal' ? '<80%'
    : rounded === 100 && used !== cap ? (used < cap ? '<100%' : '>100%')
    : `${rounded.toLocaleString(locale)}%`
  return <div className="dashboard-quota-row" data-tone={tone}>
    <dt>{label}</dt>
    <dd>
      {used.toLocaleString(locale)} / {cap.toLocaleString(locale)} <span className="dashboard-quota-percent">{percent}</span>
      <span className="dashboard-quota-track" aria-hidden="true"><span style={{ width: `${width}%` }} /></span>
    </dd>
  </div>
}

function BudgetPanel({ token }: { token: string }) {
  const t = useTranslate()
  const [budget, setBudget] = useState<CopilotBudget | null>(null)
  const [error, setError] = useState('')
  const [attempt, setAttempt] = useState(0)
  useEffect(() => {
    let active = true
    getCopilotBudget(token).then(value => {
      if (active) setBudget(value)
    }).catch(cause => { if (active) setError(errorMessage(cause)) })
    return () => { active = false }
  }, [token, attempt])
  const vndPerPackage = 500
  return (
    <section className="panel enterprise-settings-card" aria-labelledby="budget-title">
      <div className="enterprise-settings-heading">
        <span className="enterprise-icon"><Gauge size={22} aria-hidden="true" /></span>
        <h2 id="budget-title">{t("Hạn mức Copilot theo tháng")}</h2>
      </div>
      {budget ? <>
        <p className="subtitle">{t("Tháng")} {budget.year_month}</p>
        <dl className="ai-policy-values">
          <BudgetUsage label={t("Gói đã dùng / hạn mức")} used={budget.package_count} cap={budget.max_monthly_packages} />
          <BudgetUsage label={t("Lượt gọi AI / hạn mức")} used={budget.total_calls} cap={budget.max_monthly_calls} />
          <div><dt>{t("Chi phí dự toán / trần tháng (500 VND/gói)")}</dt><dd>{formatTokenLimit(budget.package_count * vndPerPackage)} / {formatTokenLimit(budget.max_monthly_packages * vndPerPackage)} VND</dd></div>
        </dl>
      </> : error ? <WorkspaceState status="error" title={t("Không tải được hạn mức")} description={t(error)} compact>
        <button className="secondary-button" onClick={() => { setError(''); setAttempt(n => n + 1) }}>{t("Thử lại")}</button>
      </WorkspaceState> : <p role="status">{t("Đang tải hạn mức…")}</p>}
    </section>
  )
}

function KillSwitchPanel({ token, isAdmin }: { token: string; isAdmin: boolean }) {
  const t = useTranslate()
  const english = useSettings().language === 'en'
  const [state, setState] = useState<AiKillSwitchState | null>(null)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [saving, setSaving] = useState(false)
  const [attempt, setAttempt] = useState(0)
  const [target, setTarget] = useState<boolean | null>(null)
  const [reason, setReason] = useState('')

  useEffect(() => {
    let active = true
    getAiKillSwitch(token).then(value => {
      if (active) setState(value)
    }).catch(cause => { if (active) setError(errorMessage(cause)) })
    return () => { active = false }
  }, [token, attempt])

  async function confirmChange() {
    if (!isAdmin || !state || saving || target === null || (!target && !reason.trim())) return
    setSaving(true)
    try {
      const saved = await updateAiKillSwitch(token, { enabled: target, reason: reason.trim() })
      setState(saved)
      if (saved.enabled === target) setMessage(saved.enabled ? 'Đã bật chức năng sinh AI.' : 'Đã tắt chức năng sinh AI.')
      else setError('Máy chủ chưa áp dụng thay đổi. Vui lòng kiểm tra trạng thái hiện tại.')
    } catch (cause) {
      setState(null)
      setError(errorMessage(cause))
    } finally {
      setTarget(null)
      setSaving(false)
    }
  }

  return (
    <section className="panel enterprise-settings-card" aria-labelledby="kill-switch-title">
      <div className="enterprise-settings-heading">
        <span className="enterprise-icon"><ShieldCheck size={22} aria-hidden="true" /></span>
        <h2 id="kill-switch-title">{t("Kiểm soát khẩn cấp AI")}</h2>
      </div>
      {state && <div className="enterprise-setting ai-generation" data-enabled={state.enabled}>
        <p className="ai-generation-status" role="status">
          {state.enabled ? <CheckCircle2 size={17} aria-hidden /> : <AlertCircle size={17} aria-hidden />}
          {state.enabled
            ? (english ? 'Kill-Switch off · AI generation enabled' : 'Kill-Switch tắt · Cho phép sinh AI')
            : (english ? 'Kill-Switch on · AI generation blocked' : 'Kill-Switch bật · Đã chặn sinh AI')}
        </p>
        <label className="enterprise-switch">
          <span><strong>{t("Chức năng sinh AI")}</strong><small>{state.enabled ? t('Đang bật') : t('Đang tắt')}</small></span>
          <input type="checkbox" role="switch" aria-label={t("Chức năng sinh AI")} checked={state.enabled}
            disabled={!isAdmin || target !== null || saving} onChange={event => {
              setTarget(event.target.checked)
              setReason('')
              setError('')
              setMessage('')
            }} />
          <span className="enterprise-switch-track" aria-hidden="true" />
        </label>
        {state.reason && <p className="subtitle">{t("Lý do:")} {state.reason}</p>}
        {!isAdmin && <p className="subtitle">{t("Chỉ quản trị viên được thay đổi trạng thái.")}</p>}
      </div>}
      {!state && !error && <p role="status">{t("Đang tải trạng thái AI…")}</p>}
      {error && <WorkspaceState status="error" title={state ? t('Chưa áp dụng thay đổi') : t('Không xác định được trạng thái AI')} description={t(error)} compact>
        {!state && <button className="secondary-button" onClick={() => { setError(''); setAttempt(n => n + 1) }}>{t("Thử lại")}</button>}
      </WorkspaceState>}
      {isAdmin && target !== null && <form className="enterprise-setting" onSubmit={event => { event.preventDefault(); void confirmChange() }}>
        <h3>{target ? t('Xác nhận bật chức năng sinh AI?') : t('Xác nhận tắt chức năng sinh AI?')}</h3>
        {!target && <label className="field-label">{t("Lý do tắt AI")}
          <textarea autoFocus required value={reason} disabled={saving} onChange={event => setReason(event.target.value)} />
        </label>}
        <div className="form-actions">
          <button type="button" className="secondary-button" disabled={saving} onClick={() => setTarget(null)}>{t("Hủy")}</button>
          <button className="primary-button" disabled={saving || (!target && !reason.trim())}>{t("Xác nhận")} {target ? t('bật') : t('tắt')}</button>
        </div>
      </form>}
      {saving && <p role="status">{t("Đang cập nhật trạng thái AI…")}</p>}
      {message && <p className="enterprise-notice is-success" role="status">{t(message)}</p>}
    </section>
  )
}

interface ExitExportData {
  exported_at: string
  standard: string
  cases: unknown[]
  knowledge_references: unknown[]
  mappings: unknown[]
  versions: Record<string, unknown>
  audit_logs: unknown[]
}

async function readFullExport(token: string): Promise<ExitExportData> {
  const base = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/$/, '')
  const response = await fetch(`${base}/api/v1/admin/exit-export?format=json`, {
    headers: { Authorization: `Bearer ${token}` }, cache: 'no-store',
  }).catch(() => { throw new Error('Không thể kết nối với máy chủ để tải gói JSON.') })
  if (response.status === 401) throw new Error('Phiên đăng nhập không hợp lệ. Vui lòng đăng nhập lại.')
  if (response.status === 403) throw new Error('Bạn không có quyền thực hiện thao tác này.')
  if (!response.ok) throw new Error(`Không thể tải gói JSON (HTTP ${response.status}).`)
  const data = await response.json().catch(() => null)
  if (!data || typeof data.exported_at !== 'string' || typeof data.standard !== 'string' ||
      !Array.isArray(data.cases) || !Array.isArray(data.knowledge_references) || !Array.isArray(data.mappings) ||
      !Array.isArray(data.audit_logs) || !data.versions || typeof data.versions !== 'object' || Array.isArray(data.versions)) {
    throw new Error('Gói JSON bàn giao không đúng cấu trúc 5 bộ dữ liệu.')
  }
  return data
}

function ExitExportPanel({ token }: { token: string }) {
  const t = useTranslate()
  const [busy, setBusy] = useState<'zip' | 'json' | null>(null)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [data, setData] = useState<ExitExportData | null>(null)
  const [showFull, setShowFull] = useState(false)

  async function run(format: 'zip' | 'json') {
    if (busy) return
    setBusy(format)
    setError('')
    setMessage('')
    try {
      if (format === 'zip') {
        await downloadExitExportZip(token)
        setMessage('Đã bắt đầu tải songnhat-exit-export.zip.')
      } else {
        setData(null)
        setShowFull(false)
        setData(await readFullExport(token))
        setMessage('Đã tải đủ 5 bộ dữ liệu JSON.')
      }
    } catch (cause) {
      setError(errorMessage(cause))
    } finally {
      setBusy(null)
    }
  }
  return (
    <section className="panel enterprise-settings-card" aria-labelledby="exit-export-title">
      <div className="enterprise-settings-heading">
        <span className="enterprise-icon"><ArrowDownToLine size={22} aria-hidden="true" /></span>
        <h2 id="exit-export-title">{t("Bàn giao dữ liệu (Exit Export)")}</h2>
      </div>
      <div className="form-actions">
        <button className="primary-button" disabled={!!busy} onClick={() => void run('zip')}>{t("Tải gói Exit Export (ZIP)")}</button>
        <button className="secondary-button" disabled={!!busy} onClick={() => void run('json')}>{t("Xem JSON")}</button>
      </div>
      {busy && <p role="status">{busy === 'zip' ? t('Đang tải gói ZIP…') : t('Đang tải dữ liệu JSON…')}</p>}
      {message && <p className="enterprise-notice is-success" role="status">{t(message)}</p>}
      {error && <p className="enterprise-notice is-error" role="alert">{t(error)}</p>}
      {data && <>
        <dl className="ai-policy-values">
          <div><dt>{t("Hồ sơ hỗ trợ")}</dt><dd>{formatTokenLimit(data.cases.length)}</dd></div>
          <div><dt>{t("Tham chiếu tri thức")}</dt><dd>{formatTokenLimit(data.knowledge_references.length)}</dd></div>
          <div><dt>{t("Ánh xạ")}</dt><dd>{formatTokenLimit(data.mappings.length)}</dd></div>
          <div><dt>{t("Phiên bản lược đồ")}</dt><dd>{String(data.versions.export_schema_version ?? '—')}</dd></div>
          <div><dt>{t("Nhật ký kiểm toán")}</dt><dd>{formatTokenLimit(data.audit_logs.length)}</dd></div>
        </dl>
        {showFull ? <pre aria-label={t("Nội dung JSON đầy đủ")} style={{ overflow: 'auto', maxHeight: '24rem' }}>{JSON.stringify(data, null, 2)}</pre> :
          <button className="secondary-button" disabled={!!busy} onClick={() => setShowFull(true)}>{t("Xem nội dung JSON đầy đủ")}</button>}
      </>}
    </section>
  )
}

function DemoAISettings() {
  const t = useTranslate()
  const { role } = useAuth()
  const isAdmin = role === 'ADMIN'


const [config, setConfig] = useState<AIConfig>(loadConfig)
const [savedConfig, setSavedConfig] = useState<AIConfig>(loadConfig)
const [message, setMessage] = useState('')

const hasChanges =
  config.safetyChecker !== savedConfig.safetyChecker ||
  config.intentModel !== savedConfig.intentModel ||
  config.confidenceThreshold !== savedConfig.confidenceThreshold

  const blocker = useBlocker(isAdmin && hasChanges)

  useEffect(() => {
    if (blocker.state !== 'blocked') return

    const confirmed = window.confirm(
      t('Bạn có thay đổi cấu hình AI chưa lưu.\n\n' +
      'Bạn có chắc muốn rời trang và bỏ các thay đổi này?')
    )

    if (confirmed) {
      blocker.proceed()
    } else {
      blocker.reset()
    }
  }, [blocker])

  useBeforeUnload(
    useCallback(
      (event) => {
        if (!isAdmin || !hasChanges) return

        event.preventDefault()
        event.returnValue = ''
      },
      [isAdmin, hasChanges]
    )
  )

  useEffect(() => {
    if (!isAdmin || !hasChanges) return

    function handleBeforeUnload(event: BeforeUnloadEvent) {
      event.preventDefault()
      event.returnValue = ''
    }

    window.addEventListener('beforeunload', handleBeforeUnload)

    return () => {
      window.removeEventListener('beforeunload', handleBeforeUnload)
    }
  }, [isAdmin, hasChanges])

function saveSettings() {
  if (!isAdmin || !hasChanges) return

  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(config))
    setSavedConfig({ ...config })
    setMessage('Đã lưu cấu hình thử nghiệm trên trình duyệt.')
  } catch {
    setMessage('Không thể lưu cấu hình trên trình duyệt.')
  }
}

function resetSettings() {
  if (!isAdmin) return

  const confirmed = window.confirm(
    t('Bạn có chắc muốn khôi phục cấu hình AI về mặc định?')
  )

  if (!confirmed) return

  try {
    localStorage.setItem(
      STORAGE_KEY,
      JSON.stringify(defaultConfig)
    )

    setConfig({ ...defaultConfig })
    setSavedConfig({ ...defaultConfig })

    setMessage(
      'Đã khôi phục và lưu cấu hình mặc định thành công.'
    )
  } catch {
    setMessage('Không thể khôi phục cấu hình.')
  }
}


  return (
    <div className="enterprise-page enterprise-settings workspace-page ai-settings-edit">
      <WorkspacePageHeader title={t("Cài đặt AI")} description={t("Cấu hình phân loại ticket và kiểm tra cảnh báo an toàn.")} icon={Sparkles} />

      <p className="enterprise-notice" role="note">
        {isAdmin ? <Info size={18} aria-hidden="true" /> : <LockKeyhole size={18} aria-hidden="true" />}
        {isAdmin
          ? t('Cấu hình thử nghiệm được lưu trên trình duyệt này.')
          : t('Bạn có quyền xem. Quản trị viên có quyền chỉnh sửa cấu hình thử nghiệm.')}
      </p>

      <div className="enterprise-settings-grid">
        <section className="panel enterprise-settings-card" aria-labelledby="ai-safety-title">
          <div className="enterprise-settings-heading">
            <span className="enterprise-icon is-success"><ShieldCheck size={22} aria-hidden="true" /></span>
            <div><h2 id="ai-safety-title">{t("Kiểm tra an toàn")}</h2><p className="subtitle">{t("Các thiết lập phát hiện cảnh báo trong yêu cầu hỗ trợ.")}</p></div>
          </div>

          <div className="enterprise-setting">
            <label className="enterprise-switch">
              <span><strong>{t("Phát hiện cảnh báo")}</strong><small>{t("Bật hoặc tắt bộ kiểm tra an toàn.")}</small></span>
              <input type="checkbox" role="switch" checked={config.safetyChecker} disabled={!isAdmin} onChange={event => {
                setConfig(current => ({ ...current, safetyChecker: event.target.checked }))
                setMessage('')
              }} />
              <span className="enterprise-switch-track" aria-hidden="true" />
            </label>
            <span className={`enterprise-tag ${config.safetyChecker ? 'is-success' : ''}`}>{config.safetyChecker ? t('Đang bật') : t('Đang tắt')}</span>
          </div>

          <div className="enterprise-setting">
            <h3 className="enterprise-icon-title"><Tags size={17} aria-hidden="true" /> {t("Từ khóa cảnh báo")}</h3>
            <p className="subtitle">{t("Danh sách minh họa, chỉ đọc.")}</p>
            <div className="ai-keyword-list">
              {safeKeywords.map(keyword => <span className="ai-keyword" key={keyword}>{t(keyword)}</span>)}
            </div>
          </div>
        </section>

        <section className="panel enterprise-settings-card" aria-labelledby="ai-routing-title">
          <div className="enterprise-settings-heading">
            <span className="enterprise-icon"><Bot size={22} aria-hidden="true" /></span>
            <div><h2 id="ai-routing-title">{t("Phân loại yêu cầu")}</h2><p className="subtitle">{t("Mô hình thử nghiệm và ngưỡng tin cậy cho gợi ý.")}</p></div>
          </div>
          <div className="enterprise-setting model-setting">
            <label className="field-label">{t("Mô hình phân loại")}
              <select value={config.intentModel} disabled={!isAdmin} onChange={event => {
                setConfig(current => ({ ...current, intentModel: event.target.value }))
                setMessage('')
              }}>
                <option value="default">{t("Mô hình mặc định")}</option>
                <option value="enhanced">{t("Mô hình nâng cao")}</option>
              </select>
            </label>
            <p className="subtitle">{config.intentModel === 'default' ? t('Dùng cấu hình phân loại mặc định cho bản thử nghiệm.') : t('Tùy chọn nâng cao dùng để minh họa trên bản thử nghiệm.')}</p>
          </div>

          <div className="enterprise-setting">
            <div className="enterprise-section-heading">
              <label className="enterprise-icon-title" htmlFor="confidence-threshold"><Gauge size={17} aria-hidden="true" /> {t("Ngưỡng độ tin cậy")}</label>
              <output className="enterprise-tag" htmlFor="confidence-threshold">{config.confidenceThreshold}%</output>
            </div>
            <div className="confidence-slider">
              <span className="confidence-slider-fill" aria-hidden="true" style={{ transform: `scaleX(${config.confidenceThreshold / 100})` }} />
              <input id="confidence-threshold" type="range" min="0" max="100" step="5" value={config.confidenceThreshold} disabled={!isAdmin} onChange={event => {
              setConfig(current => ({ ...current, confidenceThreshold: Number(event.target.value) }))
              setMessage('')
              }} />
            </div>
            <div className="ai-threshold-marks" aria-hidden="true"><span>0%</span><span>50%</span><span>100%</span></div>
            <p className="subtitle">
              {config.confidenceThreshold < 50
                ? t('Ngưỡng thấp có thể cho nhiều gợi ý hơn với độ tin cậy thấp hơn.')
                : config.confidenceThreshold < 80
                  ? t('Ngưỡng trung bình cân bằng số lượng gợi ý và độ tin cậy.')
                  : t('Ngưỡng cao đòi hỏi độ tin cậy lớn hơn trước khi đưa ra gợi ý.')}
            </p>
          </div>
        </section>
      </div>

      <section className="panel enterprise-settings-footer" aria-label={t("Lưu cấu hình AI")}>
        <div>
          <p className={`enterprise-inline enterprise-save-state ${hasChanges ? 'is-pending' : ''}`} role="status">
            {hasChanges ? <AlertCircle size={17} aria-hidden="true" /> : <CheckCircle2 size={17} aria-hidden="true" />}
            {hasChanges ? t('Có thay đổi chưa lưu') : t('Không có thay đổi chờ lưu')}
          </p>
          <p className="subtitle">{t("Nhân viên cần kiểm tra gợi ý AI trước khi áp dụng.")}</p>
        </div>
        <div className="form-actions">
          <button type="button" className="secondary-button" disabled={!isAdmin} onClick={resetSettings}><RotateCcw size={16} aria-hidden="true" /> {t("Khôi phục mặc định")}</button>
          <button type="button" className="primary-button" disabled={!isAdmin || !hasChanges} onClick={saveSettings}><Save size={16} aria-hidden="true" /> {t("Lưu thay đổi")}</button>
        </div>
      </section>
      {message && <p className={`enterprise-notice ${message.startsWith('Không thể') ? 'is-error' : 'is-success'}`} role="status">
        {message.startsWith('Không thể') ? <AlertCircle size={17} aria-hidden="true" /> : <CheckCircle2 size={17} aria-hidden="true" />}
        {t(message)}
      </p>}
    </div>
  )
}
