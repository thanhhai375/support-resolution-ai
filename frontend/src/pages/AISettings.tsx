import { useCallback, useEffect, useState } from 'react'
import { useBeforeUnload, useBlocker } from 'react-router-dom'
import { AlertCircle, ArrowDownToLine, ArrowUpFromLine, Bot, CheckCircle2, Gauge, Info, LockKeyhole, RotateCcw, Save, ShieldCheck, Sparkles, Tags } from 'lucide-react'
import { useAuth } from '../auth/AuthProvider'
import StatCard from '../components/StatCard'
import WorkspaceState from '../components/WorkspaceState'
import { isCopilotDemo } from '../services/copilotService'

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
    <div className="enterprise-page enterprise-settings">
      <header className="page-title-row settings-overview">
        <span className="enterprise-icon"><Sparkles size={25} aria-hidden="true" /></span>
        <div>
          <h1>Cài đặt AI</h1>
          <p className="subtitle">Xem cấu hình Copilot trên máy chủ.</p>
        </div>
      </header>

      <p className="enterprise-notice" role="note">
        <LockKeyhole size={18} aria-hidden="true" />
        Cấu hình chỉ đọc. Máy chủ chưa hỗ trợ cập nhật từ trang này.
      </p>

      {loading && <span className="sr-only" role="status">Đang tải cấu hình Copilot…</span>}
      {loadError && (
        <WorkspaceState status="error" title="Không tải được cấu hình Copilot" description={loadError} compact>
          {token && <button type="button" className="secondary-button" onClick={() => {
            setError('')
            setAttempt(current => current + 1)
          }}><RotateCcw size={16} aria-hidden="true" /> Thử lại</button>}
        </WorkspaceState>
      )}

      <div className="stats-grid" style={{ marginBottom: 0, overflowWrap: 'anywhere' }}>
        <StatCard label="Phiên bản model" value={modelVersion || '—'} loading={loading} helper="Mô hình Copilot đang áp dụng" icon={Bot} tone="purple" />
        <StatCard label="Giới hạn token đầu vào" value={formatTokenLimit(policy?.max_input_tokens)} loading={loading} helper="Tối đa cho mỗi yêu cầu" icon={ArrowDownToLine} tone="blue" />
        <StatCard label="Giới hạn token đầu ra" value={formatTokenLimit(policy?.max_output_tokens)} loading={loading} helper="Tối đa cho mỗi phản hồi" icon={ArrowUpFromLine} tone="green" />
      </div>

      <div className="enterprise-settings-grid">
        <section className="panel enterprise-settings-card" aria-labelledby="server-ai-safety-title">
          <div className="enterprise-settings-heading">
            <span className="enterprise-icon"><ShieldCheck size={22} aria-hidden="true" /></span>
            <h2 id="server-ai-safety-title">Kiểm tra an toàn</h2>
          </div>
          <div className="enterprise-setting">
            <h3>Trạng thái bộ kiểm tra an toàn</h3>
            <p className="subtitle">Chưa có dữ liệu</p>
          </div>
          <div className="enterprise-setting">
            <h3 className="enterprise-icon-title"><Tags size={17} aria-hidden="true" /> Từ khóa cảnh báo</h3>
            <p className="subtitle">Chưa có dữ liệu</p>
          </div>
        </section>

        <section className="panel enterprise-settings-card" aria-labelledby="server-ai-routing-title">
          <div className="enterprise-settings-heading">
            <span className="enterprise-icon"><Bot size={22} aria-hidden="true" /></span>
            <h2 id="server-ai-routing-title">Phân loại yêu cầu</h2>
          </div>
          <div className="enterprise-setting">
            <h3>Mô hình phân loại</h3>
            <p className="subtitle">Chưa có dữ liệu</p>
          </div>
          <div className="enterprise-setting">
            <h3 className="enterprise-icon-title"><Gauge size={17} aria-hidden="true" /> Ngưỡng độ tin cậy</h3>
            <p className="subtitle">Chưa có dữ liệu</p>
          </div>
        </section>
      </div>
    </div>
  )
}

function DemoAISettings() {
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
      'Bạn có thay đổi cấu hình AI chưa lưu.\n\n' +
      'Bạn có chắc muốn rời trang và bỏ các thay đổi này?'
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
    'Bạn có chắc muốn khôi phục cấu hình AI về mặc định?'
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
    <div className="enterprise-page enterprise-settings">
      <header className="page-title-row settings-overview">
        <span className="enterprise-icon"><Sparkles size={25} aria-hidden="true" /></span>
        <div>
          <h1>Cài đặt AI</h1>
          <p className="subtitle">Cấu hình phân loại ticket và kiểm tra cảnh báo an toàn.</p>
        </div>
      </header>

      <p className="enterprise-notice" role="note">
        {isAdmin ? <Info size={18} aria-hidden="true" /> : <LockKeyhole size={18} aria-hidden="true" />}
        {isAdmin
          ? 'Cấu hình thử nghiệm được lưu trên trình duyệt này.'
          : 'Bạn có quyền xem. Quản trị viên có quyền chỉnh sửa cấu hình thử nghiệm.'}
      </p>

      <div className="enterprise-settings-grid">
        <section className="panel enterprise-settings-card" aria-labelledby="ai-safety-title">
          <div className="enterprise-settings-heading">
            <span className="enterprise-icon is-success"><ShieldCheck size={22} aria-hidden="true" /></span>
            <div><h2 id="ai-safety-title">Kiểm tra an toàn</h2><p className="subtitle">Các thiết lập phát hiện cảnh báo trong yêu cầu hỗ trợ.</p></div>
          </div>

          <div className="enterprise-setting">
            <label className="enterprise-switch">
              <span><strong>Phát hiện cảnh báo</strong><small>Bật hoặc tắt bộ kiểm tra an toàn.</small></span>
              <input type="checkbox" role="switch" checked={config.safetyChecker} disabled={!isAdmin} onChange={event => {
                setConfig(current => ({ ...current, safetyChecker: event.target.checked }))
                setMessage('')
              }} />
              <span className="enterprise-switch-track" aria-hidden="true" />
            </label>
            <span className={`enterprise-tag ${config.safetyChecker ? 'is-success' : ''}`}>{config.safetyChecker ? 'Đang bật' : 'Đang tắt'}</span>
          </div>

          <div className="enterprise-setting">
            <h3 className="enterprise-icon-title"><Tags size={17} aria-hidden="true" /> Từ khóa cảnh báo</h3>
            <p className="subtitle">Danh sách minh họa, chỉ đọc.</p>
            <div className="ai-keyword-list">
              {safeKeywords.map(keyword => <span className="ai-keyword" key={keyword}>{keyword}</span>)}
            </div>
          </div>
        </section>

        <section className="panel enterprise-settings-card" aria-labelledby="ai-routing-title">
          <div className="enterprise-settings-heading">
            <span className="enterprise-icon"><Bot size={22} aria-hidden="true" /></span>
            <div><h2 id="ai-routing-title">Phân loại yêu cầu</h2><p className="subtitle">Mô hình thử nghiệm và ngưỡng tin cậy cho gợi ý.</p></div>
          </div>
          <div className="enterprise-setting model-setting">
            <label className="field-label">Mô hình phân loại
              <select value={config.intentModel} disabled={!isAdmin} onChange={event => {
                setConfig(current => ({ ...current, intentModel: event.target.value }))
                setMessage('')
              }}>
                <option value="default">Mô hình mặc định</option>
                <option value="enhanced">Mô hình nâng cao</option>
              </select>
            </label>
            <p className="subtitle">{config.intentModel === 'default' ? 'Dùng cấu hình phân loại mặc định cho bản thử nghiệm.' : 'Tùy chọn nâng cao dùng để minh họa trên bản thử nghiệm.'}</p>
          </div>

          <div className="enterprise-setting">
            <div className="enterprise-section-heading">
              <label className="enterprise-icon-title" htmlFor="confidence-threshold"><Gauge size={17} aria-hidden="true" /> Ngưỡng độ tin cậy</label>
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
                ? 'Ngưỡng thấp có thể cho nhiều gợi ý hơn với độ tin cậy thấp hơn.'
                : config.confidenceThreshold < 80
                  ? 'Ngưỡng trung bình cân bằng số lượng gợi ý và độ tin cậy.'
                  : 'Ngưỡng cao đòi hỏi độ tin cậy lớn hơn trước khi đưa ra gợi ý.'}
            </p>
          </div>
        </section>
      </div>

      <section className="panel enterprise-settings-footer" aria-label="Lưu cấu hình AI">
        <div>
          <p className={`enterprise-inline enterprise-save-state ${hasChanges ? 'is-pending' : ''}`} role="status">
            {hasChanges ? <AlertCircle size={17} aria-hidden="true" /> : <CheckCircle2 size={17} aria-hidden="true" />}
            {hasChanges ? 'Có thay đổi chưa lưu' : 'Không có thay đổi chờ lưu'}
          </p>
          <p className="subtitle">Nhân viên cần kiểm tra gợi ý AI trước khi áp dụng.</p>
        </div>
        <div className="form-actions">
          <button type="button" className="secondary-button" disabled={!isAdmin} onClick={resetSettings}><RotateCcw size={16} aria-hidden="true" /> Khôi phục mặc định</button>
          <button type="button" className="primary-button" disabled={!isAdmin || !hasChanges} onClick={saveSettings}><Save size={16} aria-hidden="true" /> Lưu thay đổi</button>
        </div>
      </section>
      {message && <p className={`enterprise-notice ${message.startsWith('Không thể') ? 'is-error' : 'is-success'}`} role="status">
        {message.startsWith('Không thể') ? <AlertCircle size={17} aria-hidden="true" /> : <CheckCircle2 size={17} aria-hidden="true" />}
        {message}
      </p>}
    </div>
  )
}
