import { useTranslate } from '../preferences/settings'
import type { InputHTMLAttributes } from 'react'
import type { LucideIcon } from 'lucide-react'
import { CircleAlert, Eye, EyeOff } from 'lucide-react'

interface AuthFieldProps extends InputHTMLAttributes<HTMLInputElement> {
  id: string
  label: string
  icon: LucideIcon
  error?: string
  passwordVisibility?: { visible: boolean; toggle: () => void }
}

export default function AuthField({ id, label, icon: Icon, error, passwordVisibility, ...input }: AuthFieldProps) {
  const t = useTranslate()
  return (
    <div className="auth-field">
      <label htmlFor={id}>{t(label)}</label>
      <div className="auth-input-wrap">
        <Icon className="auth-input-icon" size={18} aria-hidden="true" />
        <input
          {...input}
          id={id}
          type={passwordVisibility ? (passwordVisibility.visible ? 'text' : 'password') : input.type}
          aria-invalid={error ? true : input['aria-invalid']}
          aria-describedby={error ? `${id}-error` : input['aria-describedby']}
        />
        {passwordVisibility && (
          <button
            type="button"
            className="auth-password-toggle"
            aria-label={t(`Hiện ${label.toLocaleLowerCase('vi')}`)}
            aria-pressed={passwordVisibility.visible}
            aria-controls={id}
            disabled={input.disabled}
            onClick={passwordVisibility.toggle}
          >
            {passwordVisibility.visible ? <EyeOff size={18} aria-hidden="true" /> : <Eye size={18} aria-hidden="true" />}
          </button>
        )}
      </div>
      {error && <p className="auth-field-error" id={`${id}-error`} role="alert"><CircleAlert size={15} aria-hidden="true" />{t(error)}</p>}
    </div>
  )
}
