import { productLabel, useSettings, useTranslate } from '../preferences/settings'
import { useMemo, useState } from 'react'
import type { FormEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import WorkspaceDialog from '../components/WorkspaceDialog'
import TicketSourceNotice from '../components/TicketSourceNotice'
import WorkspacePageHeader from '../components/WorkspacePageHeader'
import { useTickets } from '../context/TicketsProvider'
import { useDashboardSummary } from '../context/DashboardSummaryProvider'
import TicketLiveFeedTable from '../components/TicketLiveFeedTable'
import type { Ticket, TicketPriority } from '../types/ticket'
import type { CreateTicketInput } from '../services/ticketService'
import { ShieldCheck, ShieldAlert, AlertCircle, Plus, X, TicketPlus, Ticket as TicketIcon, Hourglass, CircleCheck } from 'lucide-react'

interface TicketListProps {
  tickets: Ticket[]
  loading: boolean
  onCreate: (ticket: CreateTicketInput) => Promise<void>
}

export default function TicketList({ tickets, loading, onCreate }: TicketListProps) {
  const t = useTranslate()
  const locale = useSettings().language === 'en' ? 'en-GB' : 'vi-VN'
  const { data, status, refresh: refreshDashboardSummary } = useDashboardSummary()
  const { ticketLoadFailed, demo, ticketOptions, optionsLoading, optionsError, reloadTicketOptions, metrics, dataSource } = useTickets()
  const [creating, setCreating] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const navigate = useNavigate()
  const [title, setTitle] = useState('')
  const [customerName, setCustomerName] = useState('')
  const [description, setDescription] = useState('')
  const [priority, setPriority] = useState<TicketPriority>('MEDIUM')
  const [isHazardEscalated, setIsHazardEscalated] = useState(false)
  const [hazardReason, setHazardReason] = useState('')
  const [formError, setFormError] = useState('')
  const [productId, setProductId] = useState('')
  const [categoryId, setCategoryId] = useState('')
  const [serialNumber, setSerialNumber] = useState('')
  const [firmwareVersion, setFirmwareVersion] = useState('')
  const [intendedRecipient, setIntendedRecipient] = useState('')
  const products = ticketOptions?.products ?? []
  const categories = ticketOptions?.categories ?? []

  function openCreateModal() {
    if (demo && !ticketOptions && !optionsLoading && !optionsError) reloadTicketOptions()
    setCreating(true)
  }

  const sortedTickets = useMemo(() => [...tickets].sort((a, b) => b.createdAt.localeCompare(a.createdAt)), [tickets])
  const hasDraft =
    title.trim() !== '' ||
    customerName.trim() !== '' ||
    description.trim() !== '' ||
    productId !== '' ||
    categoryId !== '' ||
    serialNumber.trim() !== '' ||
    firmwareVersion.trim() !== '' ||
    intendedRecipient.trim() !== '' ||
    priority !== 'MEDIUM' ||
    isHazardEscalated ||
    hazardReason.trim() !== ''

  function closeCreateModal() {
    if (submitting) return

    if (hasDraft) {
      const confirmed = window.confirm(
        t('Bạn có thông tin ticket chưa lưu.\n\n' +
        'Bạn có chắc muốn đóng và bỏ các thông tin đã nhập?')
      )

      if (!confirmed) return
    }

    resetCreateModal()
  }

  function resetCreateModal() {
    setFormError('')
    setTitle('')
    setCustomerName('')
    setDescription('')
    setPriority('MEDIUM')
    setProductId('')
    setCategoryId('')
    setSerialNumber('')
    setFirmwareVersion('')
    setIntendedRecipient('')
    setIsHazardEscalated(false)
    setHazardReason('')
    setCreating(false)
  }

  async function submitCreate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (submitting) return

    if (!title.trim()) {
      setFormError('Vui lòng nhập tiêu đề ticket.')
      return
    }

    setFormError('')
    setSubmitting(true)

    try {
      await onCreate({
        title: title.trim(),
        customerName: customerName.trim(),
        description: description.trim(),
        priority,
        productId,
        categoryId,
        serialNumber,
        firmwareVersion,
        intendedRecipient,
        isHazardEscalated,
        hazardReason: hazardReason.trim(),
      })

      refreshDashboardSummary()
      resetCreateModal()

    } catch (error) {
      setFormError(
        error instanceof Error
          ? error.message
          : 'Không thể tạo ticket. Vui lòng thử lại.'
      )
    } finally {
      setSubmitting(false)
    }
  }

  const overview = [
    { title: 'Tổng số ticket', value: metrics.total, icon: TicketIcon },
    { title: 'Chờ duyệt', value: data?.kpis.pending_review_count, icon: Hourglass },
    { title: 'Có cảnh báo an toàn', value: metrics.safetyAlerts, icon: ShieldAlert },
    { title: 'Đã giải quyết', value: metrics.resolved, icon: CircleCheck },
  ]

  return (
    <div className="enterprise-page enterprise-tickets workspace-page">
      <WorkspacePageHeader title={t("Danh sách ticket")} description={t("Quản lý, phân loại và theo dõi các yêu cầu hỗ trợ kỹ thuật.")} icon={TicketIcon}
        action={<button type="button" className="primary-button" onClick={openCreateModal}><Plus size={18} aria-hidden="true" /> {t("Tạo ticket")}</button>} />

      <TicketSourceNotice />
      {!ticketLoadFailed && (loading || dataSource === 'api') && (
        <dl className="workspace-metric-grid" aria-label={t("Tổng quan ticket")} aria-busy={loading || status === 'loading'}>
          {overview.map(({ title, value, icon: Icon }) => (
            <div className="panel workspace-metric" key={title}>
              <dt><span className="enterprise-icon"><Icon size={22} aria-hidden="true" /></span><span>{t(title)}</span></dt>
              <dd>{loading || value == null ? '—' : value.toLocaleString(locale)}</dd>
            </div>
          ))}
        </dl>
      )}
      <TicketLiveFeedTable tickets={sortedTickets} loading={loading} loadFailed={ticketLoadFailed} onSelect={ticket => navigate(`/tickets/${encodeURIComponent(ticket.id)}`)} />

      <WorkspaceDialog open={creating} labelledBy="create-ticket-title" className="create-ticket-dialog" onClose={closeCreateModal}>
          <form className="enterprise-ticket-form" onSubmit={submitCreate} aria-busy={submitting}>
            <div className="enterprise-dialog-heading">
              <span className="enterprise-icon"><TicketPlus size={21} aria-hidden="true" /></span>
              <div>
                <h2 id="create-ticket-title">{t("Tạo ticket mới")}</h2>
                <p className="subtitle">{t("Ghi nhận yêu cầu hỗ trợ của khách hàng.")}</p>
              </div>
              <button type="button" className="enterprise-icon-button" onClick={closeCreateModal} disabled={submitting} aria-label={t("Đóng")}><X size={19} aria-hidden="true" /></button>
            </div>

            <div className="enterprise-form-grid">
              <label className="field-label ticket-field-full">
                {t("Tiêu đề ticket")}
                <input data-initial-focus required maxLength={255} value={title} onChange={e => setTitle(e.target.value)} placeholder={t("Ví dụ: Biến tần báo lỗi quá dòng")} />
              </label>
              <label className="field-label">
                {t("Tên khách hàng")}
                <input maxLength={150} value={customerName} onChange={e => setCustomerName(e.target.value)} placeholder={t("Nhập tên khách hàng")} />
              </label>
              <label className="field-label">
                {t("Mức độ ưu tiên")}
                <select value={priority} onChange={e => setPriority(e.target.value as TicketPriority)}>
                  <option value="LOW">{t("Thấp")}</option><option value="MEDIUM">{t("Trung bình")}</option>
                  <option value="HIGH">{t("Cao")}</option><option value="URGENT">{t("Khẩn cấp")}</option>
                </select>
              </label>
              <label className="field-label">
                {t("Sản phẩm")}
                <select value={productId} onChange={e => setProductId(e.target.value)} disabled={!ticketOptions}>
                  <option value="">{optionsLoading ? t('Đang tải…') : t('Sản phẩm mặc định')}</option>
                  {products.map(product => <option key={product.id} value={product.id}>{productLabel(product.name, t)}</option>)}
                </select>
              </label>
              <label className="field-label">
                {t("Danh mục yêu cầu")}
                <select value={categoryId} onChange={e => setCategoryId(e.target.value)} disabled={!ticketOptions}>
                  <option value="">{optionsLoading ? t('Đang tải…') : t('Danh mục mặc định')}</option>
                  {categories.map(category => <option key={category.id} value={category.id}>{category.name}</option>)}
                </select>
              </label>
              <label className="field-label">
                {t("Số sê-ri")}
                <input name="serial_number" maxLength={150} value={serialNumber} onChange={e => setSerialNumber(e.target.value)} />
              </label>
              <label className="field-label">
                {t("Phiên bản firmware")}
                <input name="firmware_version" maxLength={100} value={firmwareVersion} onChange={e => setFirmwareVersion(e.target.value)} />
              </label>
              <label className="field-label ticket-field-full">
                {t("Người nhận dự kiến")}
                <input name="intended_recipient" maxLength={255} value={intendedRecipient} onChange={e => setIntendedRecipient(e.target.value)} />
              </label>
              <label className="field-label ticket-field-full">
                {t("Mô tả")}
                <textarea value={description} onChange={e => setDescription(e.target.value)} placeholder={t("Mô tả vấn đề khách hàng đang gặp...")} rows={3} />
              </label>
              <div className={`enterprise-safety-field ticket-field-full ${isHazardEscalated ? 'is-alert' : ''}`}>
                <label className="field-label">
                  <span>{isHazardEscalated ? <ShieldAlert size={17} aria-hidden="true" /> : <ShieldCheck size={17} aria-hidden="true" />} {t("Nhãn an toàn")}</span>
                  <select
                    value={isHazardEscalated ? 'true' : 'false'}
                    onChange={e => {
                      const checked = e.target.value === 'true'
                      setIsHazardEscalated(checked)
                      if (!checked) setHazardReason('')
                    }}
                  >
                    <option value="false">{t("Không có cảnh báo")}</option>
                    <option value="true">{t("Có cảnh báo")}</option>
                  </select>
                </label>
                {isHazardEscalated && (
                  <label className="field-label">
                    {t("Lý do cảnh báo an toàn")}
                    <textarea value={hazardReason} onChange={e => setHazardReason(e.target.value)} placeholder={t("Ví dụ: Động cơ có dấu hiệu quá nhiệt...")} rows={2} required />
                  </label>
                )}
              </div>
              {formError && <p className="enterprise-notice is-error ticket-field-full" role="alert"><AlertCircle size={18} aria-hidden="true" /> {t(formError)}</p>}
              {optionsError && (
                <div className="enterprise-notice is-error ticket-field-full" role="alert">
                  <AlertCircle size={18} aria-hidden="true" /> {t(optionsError)}
                  <button type="button" className="secondary-button" onClick={reloadTicketOptions}>{t("Thử lại")}</button>
                </div>
              )}
            </div>

            <div className="form-actions enterprise-dialog-actions">
              <button type="button" className="secondary-button" onClick={closeCreateModal} disabled={submitting}>{t("Hủy")}</button>
              <button type="submit" className="primary-button" disabled={submitting}><Plus size={17} aria-hidden="true" /> {submitting ? t('Đang tạo…') : t('Tạo ticket')}</button>
            </div>
          </form>
      </WorkspaceDialog>
    </div>
  )
}
