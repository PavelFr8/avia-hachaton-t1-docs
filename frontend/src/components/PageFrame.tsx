import type { ReactNode } from 'react'
import { Link } from 'react-router-dom'

type Props = {
  title: string
  /** Серая строка справа от заголовка: номер, количество, статус. */
  meta?: ReactNode
  /** Куда ведёт кнопка «‹» слева от заголовка. */
  back?: { to: string; label: string }
  /** Кнопки панели инструментов под заголовком. */
  actions?: ReactNode
  className?: string
  children: ReactNode
}

/** Форма в стиле учётной системы: заголовок, панель кнопок, содержимое. */
export function PageFrame({ title, meta, back, actions, className, children }: Props) {
  return <section className={'erp-form' + (className ? ' ' + className : '')} aria-labelledby="page-title">
    <div className="erp-titlebar">
      {back && <Link to={back.to} className="erp-back" aria-label={back.label}>‹</Link>}
      <h1 id="page-title">{title}</h1>
      {meta && <span className="erp-meta">{meta}</span>}
    </div>
    {actions && <div className="erp-toolbar" role="toolbar" aria-label="Действия">{actions}</div>}
    <div className="erp-body">{children}</div>
  </section>
}
