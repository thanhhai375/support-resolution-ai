import { useEffect } from 'react'
import type { ReactNode } from 'react'
import { Bot, FileSearch, ShieldCheck, Sparkles } from 'lucide-react'
import songNhatLogo from '../assets/songnhat-logo.png'
import './AuthLayout.css'

export default function AuthLayout({ children, title, registration = false }: { children: ReactNode; title: string; registration?: boolean }) {
  useEffect(() => { document.title = `${title} | Support AI` }, [title])
  return (
    <main className={`login-page auth-workspace ${registration ? 'auth-registration' : 'auth-login'}`}>
      <aside className="auth-brand-panel" aria-label="SongNhat Support Resolution AI">
        <div className="auth-wordmark">
          <span className="songnhat-mark"><img src={songNhatLogo} alt="" width={28} height={24} /></span>
          <strong>SongNhat<small>Support Resolution AI</small></strong>
        </div>

        <div className="auth-brand-content">
          <div className="auth-brand-copy">
            <h2>Trợ lý AI cho<br className="auth-desktop-break" /> hỗ trợ kỹ thuật</h2>
            <p>Tra cứu tài liệu, soạn phản hồi và kiểm tra an toàn cho động cơ và biến tần công nghiệp.</p>
          </div>
          {registration ? (
            <div className="auth-copilot">
              <div className="auth-copilot-title"><Sparkles size={21} aria-hidden="true" /> SongNhat Copilot</div>
              <ul>
                <li><FileSearch size={18} aria-hidden="true" /> Nguồn tài liệu kỹ thuật</li>
                <li><ShieldCheck size={18} aria-hidden="true" /> Kiểm tra cảnh báo an toàn</li>
              </ul>
            </div>
          ) : (
            <div className="auth-illustration" aria-hidden="true">
              <div className="auth-orbit" />
              <div className="auth-orbit auth-orbit-inner" />
              <div className="auth-ai-core"><Bot size={59} strokeWidth={1.45} /><Sparkles size={16} /></div>
              <span className="auth-satellite auth-satellite-source"><FileSearch size={23} strokeWidth={1.7} /></span>
              <span className="auth-satellite auth-satellite-safety"><ShieldCheck size={23} strokeWidth={1.7} /></span>
              <i className="auth-orbit-dot auth-orbit-dot-start" />
              <i className="auth-orbit-dot auth-orbit-dot-end" />
            </div>
          )}
        </div>
      </aside>
      <div className="auth-form-side">{children}</div>
    </main>
  )
}
