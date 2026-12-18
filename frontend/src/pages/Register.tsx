import { useTranslate } from '../preferences/settings'
import { useState } from 'react'
import type { FormEvent } from 'react'
import { Link, Navigate, useNavigate } from 'react-router-dom'
import { useAuth } from '../auth/AuthProvider'
import { readClaims } from '../auth/token'
import AuthLayout from '../layouts/AuthLayout'
import AuthField from '../components/AuthField'
import { ArrowRight, CircleAlert, LoaderCircle, LockKeyhole, Mail, UserRound, UserRoundPlus } from 'lucide-react'

export default function Register() {
  const t = useTranslate()
  const { token } = useAuth()
  const navigate = useNavigate()
  const [fullName, setFullName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [confirmation, setConfirmation] = useState('')
  const [accepted, setAccepted] = useState(false)
  const [showPassword, setShowPassword] = useState(false)
  const [showConfirmation, setShowConfirmation] = useState(false)
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  if (readClaims(token)) return <Navigate to="/dashboard" replace />

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (pending) return
    setError('')
    if (!fullName.trim()) { setError('Vui lòng nhập họ và tên.'); return }
    if (password.length < 8) { setError('Mật khẩu cần ít nhất 8 ký tự.'); return }
    if (new TextEncoder().encode(password).length > 72) { setError('Mật khẩu quá dài, vui lòng dùng tối đa 72 byte.'); return }
    if (password !== confirmation) { setError('Mật khẩu xác nhận không trùng khớp.'); return }
    if (!accepted) { setError('Vui lòng đồng ý với Điều khoản sử dụng.'); return }
    setPending(true)
    try {
      const baseUrl = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/$/, '')
      const response = await fetch(`${baseUrl}/api/auth/register`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ full_name: fullName.trim(), email: email.trim(), password }),
        signal: AbortSignal.timeout(15_000),
      })
      if (!response.ok) {
        if (response.status === 409) throw new Error('Email này đã được đăng ký. Vui lòng dùng email khác hoặc đăng nhập.')
        if (response.status === 403) throw new Error('Đăng ký tự do đang tắt. Vui lòng liên hệ quản trị viên để được cấp tài khoản.')
        if (response.status === 404 || response.status === 405) throw new Error('Máy chủ hiện chưa hỗ trợ đăng ký tài khoản. Vui lòng liên hệ quản trị viên.')
        if (response.status === 400 || response.status === 422) throw new Error('Thông tin đăng ký chưa hợp lệ. Vui lòng kiểm tra lại.')
        throw new Error('Không thể đăng ký lúc này. Vui lòng thử lại sau.')
      }
      navigate('/login', { replace: true, state: { registeredEmail: email.trim() } })
    } catch (cause) {
      setError(cause instanceof TypeError || (cause instanceof DOMException && cause.name === 'TimeoutError')
        ? 'Không kết nối được máy chủ đăng ký. Vui lòng thử lại.'
        : cause instanceof Error ? cause.message : 'Đăng ký thất bại.')
    } finally { setPending(false) }
  }

  return (
    <AuthLayout title={t("Tạo tài khoản mới")} registration>
      <section className="auth-card" aria-labelledby="register-title">
        <header className="auth-heading">
          <span className="auth-heading-icon"><UserRoundPlus size={22} aria-hidden="true" /></span>
          <h1 id="register-title">{t("Tạo tài khoản mới")}</h1>
          <p className="subtitle">{t("Đăng ký để sử dụng không gian hỗ trợ kỹ thuật SongNhat.")}</p>
        </header>
        <form className="auth-form" onSubmit={submit} aria-busy={pending}>
          <AuthField id="register-name" label={t("Họ và tên")} icon={UserRound} autoComplete="name" required
            maxLength={100} placeholder="Nguyễn Văn A" value={fullName} onChange={event => setFullName(event.target.value)} disabled={pending}
          />
          <AuthField id="register-email" label="Email" icon={Mail} type="email" autoComplete="email" required
            maxLength={254} placeholder="name@company.com" value={email} onChange={event => setEmail(event.target.value)} disabled={pending}
          />
          <AuthField id="register-password" label={t("Mật khẩu")} icon={LockKeyhole} autoComplete="new-password" required
            minLength={8} maxLength={72} aria-describedby="password-hint" placeholder={t("Ít nhất 8 ký tự")}
            value={password} onChange={event => setPassword(event.target.value)} disabled={pending}
            passwordVisibility={{ visible: showPassword, toggle: () => setShowPassword(visible => !visible) }}
          />
          <span id="password-hint" className="sr-only">{t("Mật khẩu có ít nhất 8 ký tự, tối đa 72 byte.")}</span>
          <AuthField id="register-confirmation" label={t("Xác nhận mật khẩu")} icon={LockKeyhole} autoComplete="new-password" required
            minLength={8} maxLength={72} placeholder={t("Nhập lại mật khẩu")} value={confirmation}
            onChange={event => setConfirmation(event.target.value)} disabled={pending}
            passwordVisibility={{ visible: showConfirmation, toggle: () => setShowConfirmation(visible => !visible) }}
          />
          <label className="auth-consent">
            <input type="checkbox" required checked={accepted} onChange={event => setAccepted(event.target.checked)} disabled={pending} />
            {t("Tôi đồng ý với Điều khoản sử dụng")}
          </label>
          {error && <p className="auth-feedback auth-feedback--error" role="alert"><CircleAlert size={18} aria-hidden="true" />{t(error)}</p>}
          <button type="submit" className="primary-button auth-submit" disabled={pending}>
            {pending ? <LoaderCircle size={18} className="auth-spinner" aria-hidden="true" /> : null}
            {pending ? t('Đang đăng ký…') : t('Đăng ký tài khoản')}
            {pending ? null : <ArrowRight size={17} aria-hidden="true" />}
          </button>
        </form>
        <p className="auth-switch">{t("Đã có tài khoản?")} <Link to="/login">{t("Đăng nhập")}</Link></p>
      </section>
    </AuthLayout>
  )
}
