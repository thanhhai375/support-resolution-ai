import type { ReactNode, Ref } from 'react'
import type { LucideIcon } from 'lucide-react'

export default function WorkspacePageHeader({
  title,
  description,
  icon: Icon,
  action,
  children,
  headingRef,
}: {
  title: string
  description: string
  icon: LucideIcon
  action?: ReactNode
  children?: ReactNode
  headingRef?: Ref<HTMLHeadingElement>
}) {
  return (
    <header className="workspace-page-header">
      <div className="workspace-page-heading">
        <span className="enterprise-icon"><Icon size={25} aria-hidden="true" /></span>
        <div>
          <h1 ref={headingRef} tabIndex={headingRef ? -1 : undefined}>{title}</h1>
          <p className="subtitle">{description}</p>
        </div>
        {action && <div className="workspace-page-action">{action}</div>}
      </div>
      {children}
    </header>
  )
}
