import { useTranslate } from '../preferences/settings'
import { useEffect } from 'react'
import type { ReactNode } from 'react'
import songNhatLogo from '../assets/songnhat/songnhat-logo.png'
import loginHeroBg from '../assets/songnhat/login-hero-bg.jpg'
import './AuthLayout.css'

export default function AuthLayout({
  children,
  title,
  registration = false,
}: {
  children: ReactNode
  title: string
  registration?: boolean
}) {
  const t = useTranslate()
  useEffect(() => {
    document.title = `${title} | Song Nhật — Support Resolution Copilot`
  }, [title])

  return (
    <main className={`login-page auth-workspace ${registration ? 'auth-registration' : 'auth-login'}`}>
      <div className="auth-hero-media" aria-hidden="true">
        <img src={loginHeroBg} alt="" />
      </div>
      <div className="auth-hero-veil" aria-hidden="true" />

      <div className="auth-stage">
        <aside className="auth-brand-panel" aria-label={t("Công ty TNHH TMDV Song Nhật")}>
          <div className="auth-wordmark">
            <img
              className="songnhat-flush-logo"
              src={songNhatLogo}
              alt={t("Logo Song Nhật")}
              width={60}
              height={60}
            />
            <strong>{t("CÔNG TY TNHH TMDV SONG NHẬT")}</strong>
          </div>

          <div className="auth-brand-content">
            <div className="auth-brand-copy">
              <h2>
                {t("Hệ thống Hỗ trợ & Thẩm định")}
                <br className="auth-desktop-break" /> {t("Kỹ thuật Nội bộ")}
              </h2>
              <p>
                {t("Tra cứu tài liệu chuẩn hóa, kiểm soát an toàn và phê duyệt phản hồi cho Động cơ điện & Biến tần công nghiệp.")}
              </p>
            </div>
          </div>

          <div className="auth-project-footer">
            <span className="auth-project-dash" aria-hidden="true" />
            <span>Support Resolution Copilot</span>
          </div>
        </aside>

        <div className="auth-form-side">{children}</div>
      </div>
    </main>
  )
}
