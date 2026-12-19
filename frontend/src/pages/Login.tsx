import { useTranslate } from '../preferences/settings'
import { useState } from 'react'
import type { FormEvent } from 'react'
import {
  Navigate,
  useLocation,
} from 'react-router-dom'

import { useAuth } from '../auth/AuthProvider'
import AuthLayout from '../layouts/AuthLayout'
import AuthField from '../components/AuthField'
import WorkspaceDialog from '../components/WorkspaceDialog'
import { ArrowRight, CircleAlert, CircleCheck, KeyRound, LoaderCircle, LockKeyhole, Mail } from 'lucide-react'

import {
  DEMO_AUTH_ENABLED,
  DEMO_EMAIL,
  DEMO_PASSWORD,
} from '../auth/demo'

import { login } from '../services/authService'

import { validateLogin } from '../utils/loginValidation'
import type { LoginFormErrors } from '../utils/loginValidation'

export default function Login() {
  const t = useTranslate()
  const { token, role, signIn } = useAuth()
  const location = useLocation()

  const registeredEmail: unknown = (
    location.state as {
      registeredEmail?: unknown
    } | null
  )?.registeredEmail

  const [email, setEmail] = useState(
    typeof registeredEmail === 'string'
      ? registeredEmail
      : ''
  )

  const [password, setPassword] = useState('')
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')

  const [fieldErrors, setFieldErrors] =
    useState<LoginFormErrors>({})

  const [showPassword, setShowPassword] = useState(false)
  const [showResetHelp, setShowResetHelp] = useState(false)

  const from: unknown = (
    location.state as { from?: unknown } | null
  )?.from

  const destination =
    typeof from === 'string' &&
    /^\/(?!\/)/.test(from) &&
    !from.includes('\\') &&
    !from.startsWith('/login')
      ? from
      : '/dashboard'

  if (token && role) {
  return <Navigate to={destination} replace />
}

  async function submit(
    event: FormEvent<HTMLFormElement>
  ) {
    event.preventDefault()

    if (pending) return

    const errors = validateLogin({
      email,
      password,
    })

    setFieldErrors(errors)
    setError('')

    if (Object.keys(errors).length > 0) {
      return
    }

    setPending(true)

    try {
      const response = await login({
        email,
        password,
      })

      await signIn(response.access_token)
    } catch (cause) {
      setError(
        cause instanceof Error
          ? cause.message
          : 'Đăng nhập thất bại.'
      )
    } finally {
      setPending(false)
    }
  }

  return (
    <AuthLayout title={t("Đăng nhập tài khoản")}>
      <section className="auth-card" aria-labelledby="login-title">
        <header className="auth-heading">
          <h1 id="login-title">{t("Đăng nhập hệ thống")}</h1>
          <p className="subtitle">{t("Truy cập không gian hỗ trợ kỹ thuật SongNhat")}</p>
        </header>

        {DEMO_AUTH_ENABLED && (
          <div className="demo-login-note" role="note">
            <strong>{t("Chế độ demo — không cần backend")}</strong>
            <span>{DEMO_EMAIL} / {DEMO_PASSWORD}</span>
            <button type="button" disabled={pending} onClick={() => {
              setEmail(DEMO_EMAIL)
              setPassword(DEMO_PASSWORD)
              setError('')
              setFieldErrors({})
            }}>{t("Điền tài khoản demo")}</button>
          </div>
        )}

        {typeof registeredEmail === 'string' && (
          <p className="auth-feedback auth-feedback--success" role="status">
            <CircleCheck size={18} aria-hidden="true" /> {t("Đăng ký thành công. Bạn có thể đăng nhập bằng tài khoản vừa tạo.")}
          </p>
        )}

        <form className="auth-form" onSubmit={submit} noValidate aria-busy={pending}>
          <AuthField id="login-email" label={t("Email công ty")} icon={Mail} type="email" autoComplete="username"
            value={email} placeholder="name@songnhat.com.vn" disabled={pending} error={fieldErrors.email}
            onChange={event => {
              setEmail(event.target.value)
              setFieldErrors(prev => ({ ...prev, email: undefined }))
            }}
          />
          <AuthField id="login-password" label={t("Mật khẩu")} icon={LockKeyhole} autoComplete="current-password"
            value={password} placeholder={t("Nhập mật khẩu")} disabled={pending} error={fieldErrors.password}
            passwordVisibility={{ visible: showPassword, toggle: () => setShowPassword(visible => !visible) }}
            onChange={event => {
              setPassword(event.target.value)
              setFieldErrors(prev => ({ ...prev, password: undefined }))
            }}
          />
          <div className="auth-form-options">
            <button type="button" className="auth-text-button" onClick={() => setShowResetHelp(true)}>{t("Quên mật khẩu?")}</button>
          </div>
          {error && <p className="auth-feedback auth-feedback--error" role="alert"><CircleAlert size={18} aria-hidden="true" />{t(error)}</p>}
          <button type="submit" className="primary-button auth-submit" disabled={pending}>
            {pending ? <LoaderCircle size={18} className="auth-spinner" aria-hidden="true" /> : null}
            {pending ? t('Đang đăng nhập…') : t('Đăng nhập')}
            {pending ? null : <ArrowRight size={17} aria-hidden="true" />}
          </button>
        </form>

        <p className="auth-internal-divider">{t("Chỉ dành cho nhân sự được cấp quyền")}</p>
      </section>

      <WorkspaceDialog open={showResetHelp} labelledBy="reset-title" className="auth-reset-dialog" onClose={() => setShowResetHelp(false)}>
        <div className="enterprise-dialog-heading">
          <span className="enterprise-icon"><KeyRound size={21} aria-hidden="true" /></span>
          <h2 id="reset-title">{t("Quên mật khẩu?")}</h2>
        </div>
        <div className="enterprise-dialog-content">
          <p className="subtitle">{t("Vui lòng liên hệ quản trị viên để được hỗ trợ đặt lại mật khẩu.")}</p>
        </div>
        <div className="form-actions enterprise-dialog-actions">
          <button type="button" className="primary-button" data-initial-focus onClick={() => setShowResetHelp(false)}>{t("Đóng")}</button>
        </div>
      </WorkspaceDialog>
    </AuthLayout>
  )
}
