import { type CSSProperties, type ElementType, type FormEvent, type ReactNode, useEffect, useMemo, useState } from 'react';
import { QueryClient, QueryClientProvider, useQueryClient } from '@tanstack/react-query';
import { ErrorBoundary } from '@/components/error-boundary';
import { Toaster } from '@/components/ui/toaster';
import { TooltipProvider } from '@/components/ui/tooltip';
import NotFound from '@/pages/not-found';
import {
  Activity, ArrowDownRight, ArrowRight, ArrowUpRight, Building2, CalendarClock,
  Check, ChevronDown, ChevronRight, CircleHelp, Download, FileText, Filter,
  Home, Layers3, LogOut, MoreHorizontal, Plus, Search, ShieldCheck,
  SlidersHorizontal, Users, Wallet, X,
} from 'lucide-react';
import type { CrmProperty, CrmRole, DealStage } from '@workspace/api-client-react';
import {
  getGetCrmActivitiesQueryKey, getGetCrmAnalyticsQueryKey,
  getGetCrmBookingsQueryKey, getGetCrmClientsQueryKey,
  getGetCrmDashboardSummaryQueryKey, getGetCrmDealsQueryKey,
  getGetCrmFixationsQueryKey, getGetCrmProjectsQueryKey,
  getGetCrmPropertiesQueryKey, getGetCrmPropertyQueryKey,
  getGetCrmSessionQueryKey, useBulkIndexPrices, useCheckClientFixation,
  useCreateBookingContract, useCreateClientFixation, useCreateCrmBooking, useCreateCrmDeal,
  useCreateCrmLead, useCreateCrmProject, useCreateCrmProperty, useCreatePropertyPresentation,
  useGetCrmActivities, useGetCrmAnalytics, useGetCrmBookings, useGetCrmClients,
  useGetCrmDashboardSummary, useGetCrmDeals, useGetCrmFixations,
  useGetCrmProjects, useGetCrmProperties, useGetCrmProperty,
  useGetCrmSession, useLoginCrmDemo, useLogoutCrm, useLookupPartnerByInn,
  useUpdateCrmBooking, useUpdateCrmDeal, useUpdateCrmProject, useUpdateCrmProperty,
  useUploadCrmAsset,
} from '@workspace/api-client-react';
import { Route, Switch, Link, useLocation, Router as WouterRouter } from 'wouter';

const queryClient = new QueryClient({ defaultOptions: { queries: { staleTime: 20_000, retry: 1 } } });
const money = (amount?: number | null) => new Intl.NumberFormat('ru-RU', { style: 'currency', currency: 'RUB', maximumFractionDigits: 0 }).format(amount || 0);
const compactMoney = (amount?: number | null) => new Intl.NumberFormat('ru-RU', { notation: 'compact', maximumFractionDigits: 1 }).format(amount || 0) + ' ₽';
const number = (value?: number | null) => new Intl.NumberFormat('ru-RU').format(value || 0);
const date = (value?: string | null) => value ? new Intl.DateTimeFormat('ru-RU', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }).format(new Date(value)) : '—';
const areaText = (property: Pick<CrmProperty, 'area' | 'areaUnit'>) => `${number(property.area)} ${property.areaUnit}`;
const projectPhoto = (projectName: string) => projectName === 'Сосновый берег'
  ? '/api/irtyshdev/media/images/sosnovy-main.webp'
  : '/api/irtyshdev/media/images/naberezhny-main.webp';
const propertyTypeName: Record<CrmProperty['type'], string> = { apartment: 'Квартира', house: 'Дом', land: 'Участок' };
const propertyCodeCollator = new Intl.Collator('ru-RU', { numeric: true, sensitivity: 'base' });
const roleName: Record<string, string> = { admin: 'Администратор', manager: 'Менеджер', realtor: 'Риелтор' };
const statusName: Record<string, string> = { available: 'Свободна', oral_hold: 'Устный резерв', paid_hold: 'Ипотека / бронь', sold: 'Продана' };
const stageName: Record<string, string> = { lead: 'Новый контакт', showing: 'Показ', oral_hold: 'Устный резерв', mortgage: 'Ипотека', contract: 'Договор', closed: 'Сделка закрыта' };
const stageOrder: DealStage[] = ['lead', 'showing', 'oral_hold', 'mortgage', 'contract', 'closed'];
const statusClass = (status: string) => `badge badge-${status}`;

function downloadBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = filename;
  anchor.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 0);
}

function Button({ children, onClick, variant = 'primary', disabled = false, type = 'button', testId, className = '' }: {
  children: ReactNode; onClick?: () => void; variant?: 'primary' | 'quiet' | 'outline' | 'danger' | 'small'; disabled?: boolean; type?: 'button' | 'submit'; testId: string; className?: string;
}) {
  return <button type={type} onClick={onClick} disabled={disabled} data-testid={testId} className={`button button-${variant} ${className}`}>{children}</button>;
}

function Field({ label, children, hint }: { label: string; children: ReactNode; hint?: string }) {
  return <label className="field"><span className="field-label">{label}</span>{children}{hint && <span className="field-hint">{hint}</span>}</label>;
}

function PageTitle({ eyebrow, title, description, actions }: { eyebrow: string; title: string; description?: string; actions?: ReactNode }) {
  return <div className="page-title"><div><div className="eyebrow">{eyebrow}</div><h1>{title}</h1>{description && <p>{description}</p>}</div>{actions && <div className="title-actions">{actions}</div>}</div>;
}

function Skeleton({ rows = 3 }: { rows?: number }) {
  return <div className="skeleton-stack" aria-label="Загрузка данных" data-testid="loading-skeleton">{Array.from({ length: rows }, (_, i) => <div className="skeleton-line" key={i} />)}</div>;
}

function QueryState({ loading, error, retry, children }: { loading: boolean; error: boolean; retry: () => void; children: ReactNode }) {
  if (loading) return <Skeleton />;
  if (error) return <div className="empty-state error-state"><div className="empty-icon"><CircleHelp size={22} /></div><strong>Не удалось загрузить данные</strong><span>Проверьте соединение и попробуйте ещё раз.</span><Button variant="outline" testId="button-retry" onClick={retry}>Повторить</Button></div>;
  return <>{children}</>;
}

function ArchitectureArt({ imageUrl, alt = '' }: { imageUrl?: string | null; alt?: string }) {
  return <div className="architecture-art">
    <img
      src={imageUrl || '/api/irtyshdev/media/images/naberezhny-main.webp'}
      alt={alt}
      loading={alt ? 'eager' : 'lazy'}
      decoding="async"
      width={1200}
      height={900}
    />
  </div>;
}

function PublicCatalog() {
  const { data: projects, isLoading: projectsLoading, isError: projectsError, refetch: refetchProjects } = useGetCrmProjects();
  const { data: properties, isLoading: propertiesLoading, isError: propertiesError, refetch: refetchProperties } = useGetCrmProperties({});
  const createLead = useCreateCrmLead();
  const presentation = useCreatePropertyPresentation();
  const [projectId, setProjectId] = useState('');
  const [search, setSearch] = useState('');
  const [rooms, setRooms] = useState('');
  const [propertyType, setPropertyType] = useState('');
  const [selectedProperty, setSelectedProperty] = useState<number | null>(null);
  const [leadMessage, setLeadMessage] = useState('');
  const [mortgageProgram, setMortgageProgram] = useState('family');
  const [downPayment, setDownPayment] = useState(2_500_000);
  const [mortgagePrice, setMortgagePrice] = useState(8_900_000);
  const [termYears, setTermYears] = useState(20);
  const [leadFormOpen, setLeadFormOpen] = useState(false);
  const filtered = useMemo(() => (properties || []).filter((p) =>
    (p.status === 'available' || p.status === 'oral_hold') &&
    (!projectId || String(p.projectId) === projectId) &&
    (!propertyType || p.type === propertyType) &&
    (!rooms || (p.type !== 'land' && String(p.rooms ?? '') === rooms)) &&
    (!search || `${p.code} ${p.projectName} ${p.section}`.toLowerCase().includes(search.toLowerCase())),
  ).sort((a, b) => propertyCodeCollator.compare(a.code, b.code)), [properties, projectId, rooms, propertyType, search]);
  const selectedProject = (projects || []).find((p) => String(p.id) === (projectId || String(projects?.[0]?.id)));
  const selectedSupplemental = selectedProject?.kind === 'cottage'
    ? {
      src: '/api/irtyshdev/media/images/sosnovy-interior.webp',
      alt: 'Светлая гостиная загородного дома с видом на сосновый лес',
      label: 'ИНТЕРЬЕР ДОМА',
      title: 'Тишина соснового берега',
      copy: 'Натуральное дерево, панорамный вид на лес и спокойное пространство для семейной жизни.',
    }
    : {
      src: '/api/irtyshdev/media/images/naberezhny-yard.webp',
      alt: 'Благоустроенный двор-парк без машин в жилом комплексе',
      label: 'ДВОР-ПАРК',
      title: 'Зелёное пространство без машин',
      copy: 'Перголы, прогулочные дорожки и места для отдыха формируют спокойную среду внутри квартала.',
    };
  const projectImageForProperty = (property: CrmProperty) =>
    (projects || []).find((project) => String(project.id) === String(property.projectId))?.imageUrl
    || projectPhoto(property.projectName);
  const annualRate = mortgageProgram === 'standard' ? 0.18 : 0.06;
  const monthlyRate = annualRate / 12;
  const months = termYears * 12;
  const effectiveDownPayment = Math.min(Math.max(downPayment, 0), mortgagePrice);
  const principal = Math.max(mortgagePrice - effectiveDownPayment, 0);
  const monthly = principal
    ? Math.round((principal * monthlyRate * Math.pow(1 + monthlyRate, months)) / (Math.pow(1 + monthlyRate, months) - 1))
    : 0;
  const submitLead = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const project = selectedProject || projects?.[0];
    if (!project) return;
    createLead.mutate({ data: { name: String(form.get('name')), phone: String(form.get('phone')), projectId: project.id, propertyId: selectedProperty, comment: String(form.get('comment') || '') } }, {
      onSuccess: () => { setLeadMessage('Заявка принята. Менеджер проекта свяжется с вами.'); setLeadFormOpen(false); },
      onError: () => setLeadMessage('Не удалось отправить заявку. Попробуйте ещё раз чуть позже.'),
    });
  };
  const downloadPresentation = (propertyId: number, code: string) => presentation.mutate({ data: { propertyId, mortgageProgram: mortgageProgram as 'family' | 'it' | 'standard', downPayment, termYears } }, {
    onSuccess: (blob) => downloadBlob(blob, `irtysh-${code}.pdf`),
  });

  return <main className="public-page">
    <header className="public-nav"><Link href="/" className="brand-mark"><span className="brand-symbol"><Building2 size={18} /></span><span>ИРТЫШ<span className="brand-light">ДЕВ</span><small>ДЕВЕЛОПМЕНТ · ОМСК</small></span></Link><nav><a href="#projects">Проекты</a><a href="#catalog">Квартиры</a><a href="#mortgage">Ипотека</a></nav><Link href="/login" className="nav-login">Войти в CRM <ArrowRight size={15} /></Link></header>
    <section className="public-hero"><div className="hero-copy"><div className="eyebrow light-eyebrow"><span className="live-dot" /> НЕДВИЖИМОСТЬ В ОМСКЕ</div><h1>Город, в котором<br /><em>есть место</em> вам.</h1><p>Два проекта в Омске. Продуманные планировки и каталог с демонстрационными данными для проверки сервиса.</p><div className="hero-actions"><a className="button button-light" href="#catalog">Выбрать объект <ArrowRight size={16} /></a><span className="hero-note">Проекты ИртышДевелопмент · Омск</span></div><div className="hero-meta"><span><strong>{projects?.length ?? '02'}</strong> проекта</span><span><strong>{properties?.filter(p => p.status === 'available').length ?? '—'}</strong> объектов в продаже</span><span><strong>6%</strong> семейная ипотека</span></div></div><div className="hero-visual"><ArchitectureArt imageUrl={selectedProject?.imageUrl || projectPhoto(selectedProject?.name || '')} alt={selectedProject ? `Архитектурная визуализация проекта «${selectedProject.name}»` : 'Архитектурная визуализация жилого комплекса'} /><div className="visual-stamp"><span>НОВАЯ<br />АРХИТЕКТУРА</span><ArrowDownRight size={18} /></div></div></section>
    <section className="project-strip" id="projects">
      <div className="section-kicker">НАШИ ПРОЕКТЫ <span>01 — 02</span></div>
      <QueryState loading={projectsLoading} error={projectsError} retry={() => refetchProjects()}>
        <div className="project-list">{(projects || []).map((project, index) => (
          <button className={`project-row ${String(project.id) === (projectId || String(projects?.[0]?.id)) ? 'project-active' : ''}`} key={project.id} onClick={() => setProjectId(String(project.id))} data-testid={`button-project-${project.id}`}>
            <span className="project-index">0{index + 1}</span>
            <span className="project-row-image"><img src={project.imageUrl || projectPhoto(project.name)} alt={`Архитектурный рендер проекта «${project.name}»`} loading="lazy" decoding="async" width={1200} height={900} /></span>
            <span className="project-name">{project.name}<small>{project.address}</small></span>
            <span className="project-kind">{project.kind === 'cottage' ? 'Загородный квартал' : 'Жилой комплекс'}</span>
            <span className="project-stock">{number(project.availableProperties)}<small>свободно</small></span>
            <ChevronRight size={18} />
          </button>
        ))}</div>
      </QueryState>
      {selectedProject && <div className="project-supplemental">
        <img src={selectedSupplemental.src} alt={selectedSupplemental.alt} loading="lazy" decoding="async" width={1200} height={900} />
        <div className="project-supplemental-copy">
          <span className="eyebrow">{selectedSupplemental.label}</span>
          <h3>{selectedSupplemental.title}</h3>
          <p>{selectedSupplemental.copy}</p>
        </div>
      </div>}
    </section>
    <section className="catalog-section" id="catalog"><div className="catalog-heading"><div><div className="eyebrow">ВЫБОР ПО ПЛАНИРОВКЕ</div><h2>Каталог объектов</h2><p>Демо-остаток для проверки сценариев. Перед запуском замените цены и наличие на реальные.</p></div><div className="catalog-total"><strong>{number(filtered.length)}</strong><span>вариантов<br />доступно</span></div></div>
      <div className="catalog-tools">
        <label className="search-field"><Search size={17} /><input placeholder="Найти по номеру или корпусу" value={search} onChange={(e) => setSearch(e.target.value)} data-testid="input-catalog-search" /></label>
        <label className="select-field"><span className="sr-only">Тип объекта</span><select value={propertyType} onChange={e => { setPropertyType(e.target.value); setRooms(''); }} data-testid="select-catalog-type"><option value="">Все типы объектов</option><option value="apartment">Квартиры</option><option value="house">Дома</option><option value="land">Участки</option></select><ChevronDown size={15} /></label>
        <label className="select-field"><span className="sr-only">Комнатность</span><select value={rooms} onChange={e => setRooms(e.target.value)} disabled={propertyType === 'land'} data-testid="select-catalog-rooms"><option value="">Любая комнатность</option><option value="0">Студия</option><option value="1">1-комнатная</option><option value="2">2-комнатная</option><option value="3">3-комнатная</option></select><ChevronDown size={15} /></label>
      </div>
      <QueryState loading={propertiesLoading} error={propertiesError} retry={() => refetchProperties()}>
        {filtered.length ? <div className="property-catalog">{filtered.map(property => (
          <article className={`catalog-card ${selectedProperty === property.id ? 'selected-card' : ''}`} key={property.id} data-testid={`card-property-${property.id}`}>
            <div className="catalog-card-art">
              <img className="catalog-card-photo" src={projectImageForProperty(property)} alt={`Визуализация проекта «${property.projectName}»`} loading="lazy" decoding="async" width={1200} height={900} />
              <div className="catalog-photo-shade" />
              <div className="unit-number">{property.code}</div>
              <img className="plan-thumb" src={property.planUrl || '/api/irtyshdev/media/images/plan-1k.png'} alt={`Планировка объекта ${property.code}`} loading="lazy" decoding="async" width={800} height={600} />
              <span className={statusClass(property.status)}>{statusName[property.status]}</span>
            </div>
            <div className="catalog-card-body">
              <span className="property-detail">{property.projectName} · {property.section}{property.floor ? ` · ${property.floor} этаж` : ''}</span>
              <div className="unit-title">{property.type === 'land' ? 'Земельный участок' : property.type === 'house' ? 'Дом' : property.rooms === 0 ? 'Студия' : `${property.rooms ?? '—'}-комнатная`} <span>{areaText(property)}</span></div>
              <div className="unit-price">{money(property.price)}</div>
              <div className="unit-meta"><span>{number(property.pricePerUnit)} ₽ / {property.areaUnit}</span><button className="text-button" onClick={() => { setSelectedProperty(property.id); setMortgagePrice(property.price); setDownPayment(Math.round(property.price * 0.2)); setLeadFormOpen(true); }} data-testid={`button-interest-${property.id}`}>Уточнить <ArrowRight size={14} /></button></div>
              <Button variant="outline" testId={`button-presentation-${property.id}`} onClick={() => downloadPresentation(property.id, property.code)} disabled={presentation.isPending}>{presentation.isPending ? 'Готовим файл…' : <><Download size={14} /> Презентация объекта</>}</Button>
            </div>
          </article>
        ))}</div> : <div className="empty-state"><div className="empty-icon"><Home size={21} /></div><strong>Подходящих объектов пока нет</strong><span>Измените фильтры или посмотрите второй проект.</span><Button variant="outline" testId="button-clear-filters" onClick={() => { setProjectId(''); setRooms(''); setPropertyType(''); setSearch(''); }}>Сбросить фильтры</Button></div>}
      </QueryState>
    </section>
    <section className="mortgage-section" id="mortgage"><div className="mortgage-intro"><div className="eyebrow light-eyebrow">ФИНАНСОВЫЙ РАСЧЁТ</div><h2>Сначала цифры.<br /><em>Потом решение.</em></h2><p>Расчёт ориентировочный и не является предложением банка. Итоговые условия зависят от программы и анкеты.</p><div className="mortgage-rate"><span>{mortgageProgram === 'family' ? 'СЕМЕЙНАЯ ИПОТЕКА' : mortgageProgram === 'it' ? 'IT-ИПОТЕКА' : 'СТАНДАРТНАЯ ПРОГРАММА'}</span><strong>{Math.round(annualRate * 100)}%</strong><span>до {termYears} лет</span></div></div><div className="mortgage-calculator"><div className="calc-topline"><span>КАЛЬКУЛЯТОР ПЛАТЕЖА</span><ShieldCheck size={17} /></div><Field label="Стоимость объекта"><div className="number-input"><input type="number" min="0" step="100000" value={mortgagePrice} onChange={e => setMortgagePrice(Math.max(0, Number(e.target.value)))} data-testid="input-mortgage-price" /><span>₽</span></div></Field><Field label="Первоначальный взнос"><div className="number-input"><input type="number" min="0" max={mortgagePrice} step="100000" value={downPayment} onChange={e => setDownPayment(Math.min(mortgagePrice, Math.max(0, Number(e.target.value))))} data-testid="input-down-payment" /><span>₽</span></div><input type="range" min="0" max={Math.max(Math.floor(mortgagePrice * .8), 1)} step="100000" value={Math.min(downPayment, Math.floor(mortgagePrice * .8))} onChange={e => setDownPayment(Number(e.target.value))} data-testid="range-down-payment" /></Field><Field label="Срок кредита, лет"><div className="number-input"><input type="number" min="1" max="30" value={termYears} onChange={e => setTermYears(Math.min(30, Math.max(1, Number(e.target.value))))} data-testid="input-mortgage-term" /><span>лет</span></div><input type="range" min="1" max="30" step="1" value={termYears} onChange={e => setTermYears(Number(e.target.value))} data-testid="range-mortgage-term" /></Field><Field label="Программа"><select value={mortgageProgram} onChange={e => setMortgageProgram(e.target.value)} data-testid="select-mortgage-program"><option value="family">Семейная · 6%</option><option value="it">IT-ипотека · 6%</option><option value="standard">Стандартная · 18%</option></select></Field><div className="monthly-result"><span>Платёж в месяц, примерно</span><strong>{money(monthly)}</strong><small>Срок расчёта — {termYears} лет</small></div><Button testId="button-mortgage-request" onClick={() => setLeadFormOpen(true)}>Получить персональный расчёт <ArrowRight size={15} /></Button></div></section>
    <section className="public-contact"><div><div className="eyebrow">НА СВЯЗИ</div><h2>Выбирайте без<br />спешки и давления.</h2></div><div className="contact-right"><p>Покажем планировки, ответим на вопросы по сделке и поможем собрать подходящий сценарий покупки.</p><Button testId="button-open-lead" onClick={() => setLeadFormOpen(true)}>Поговорить с менеджером <ArrowRight size={15} /></Button></div><span className="contact-address">ОМСК · НАБЕРЕЖНАЯ ИРТЫША</span></section>
    <footer className="public-footer"><Link href="/" className="brand-mark footer-brand"><span className="brand-symbol"><Building2 size={17} /></span><span>ИРТЫШ<span className="brand-light">ДЕВ</span><small>ДЕВЕЛОПМЕНТ · ОМСК</small></span></Link><span>© 2025 ИртышДевелопмент</span><Link href="/login">Для партнёров и сотрудников <ArrowRight size={14} /></Link></footer>
    {leadFormOpen && <div className="modal-backdrop" role="presentation" onMouseDown={e => { if (e.target === e.currentTarget) setLeadFormOpen(false); }}><section className="modal-card" role="dialog" aria-modal="true" aria-labelledby="lead-title"><div className="modal-head"><div><div className="eyebrow">ЗАЯВКА НА КОНСУЛЬТАЦИЮ</div><h2 id="lead-title">Давайте познакомимся.</h2></div><button className="icon-button" onClick={() => setLeadFormOpen(false)} aria-label="Закрыть" data-testid="button-close-lead"><X size={18} /></button></div><form onSubmit={submitLead} className="form-stack"><Field label="Ваше имя"><input name="name" required minLength={2} placeholder="Как к вам обращаться" data-testid="input-lead-name" /></Field><Field label="Телефон"><input name="phone" required type="tel" minLength={7} placeholder="+7 (___) ___-__-__" data-testid="input-lead-phone" /></Field><Field label="Комментарий"><textarea name="comment" rows={3} placeholder="Что важно учесть?" data-testid="input-lead-comment" /></Field><div className="form-caption">Мы используем данные только чтобы ответить на ваш запрос.</div><Button type="submit" testId="button-submit-lead" disabled={createLead.isPending}>{createLead.isPending ? 'Отправляем…' : 'Отправить заявку'} <ArrowRight size={15} /></Button></form></section></div>}
    {leadMessage && <div className="toast-message" role="status" data-testid="status-lead-message">{leadMessage}<button onClick={() => setLeadMessage('')} aria-label="Закрыть уведомление" data-testid="button-dismiss-message"><X size={14} /></button></div>}
  </main>;
}

const navItems = [
  { href: '/dashboard', label: 'Обзор', icon: Home },
  { href: '/inventory', label: 'Объекты', icon: Layers3 },
  { href: '/bookings', label: 'Бронирования', icon: CalendarClock },
  { href: '/clients', label: 'Клиенты', icon: Users },
  { href: '/deals', label: 'Сделки', icon: FileText },
  { href: '/analytics', label: 'Аналитика', icon: Activity },
];

function Workspace({ children, active }: { children: ReactNode; active: string }) {
  const { data: session, isLoading, isError, refetch } = useGetCrmSession();
  const logout = useLogoutCrm();
  const client = useQueryClient();
  const [, setLocation] = useLocation();
  if (isLoading) return <div className="workspace-load"><div className="load-mark"><Building2 size={20} /></div><Skeleton rows={5} /></div>;
  if (isError) return <div className="auth-gate"><div className="auth-card"><Building2 size={24} /><h1>Связь с CRM временно недоступна</h1><p>Повторите запрос или вернитесь в каталог.</p><Button testId="button-session-retry" onClick={() => refetch()}>Повторить</Button><Link href="/">На сайт</Link></div></div>;
  if (!session?.authenticated || !session.user) return <div className="auth-gate"><div className="auth-card"><div className="brand-symbol"><Building2 size={22} /></div><div className="eyebrow">ИРТЫШДЕВ · ВНУТРЕННИЙ КОНТУР</div><h1>Войдите, чтобы продолжить.</h1><p>Рабочее пространство доступно сотрудникам и партнёрам проекта.</p><Link className="button button-primary" href="/login">Перейти ко входу <ArrowRight size={15} /></Link><Link className="back-link" href="/">Вернуться в каталог</Link></div></div>;
  const user = session.user;
  return <div className="workspace"><aside className="sidebar"><Link href="/dashboard" className="sidebar-brand"><span className="brand-symbol"><Building2 size={19} /></span><span>ИРТЫШДЕВ<small>SALES WORKSPACE</small></span></Link><div className="sidebar-label">РАБОЧИЙ СТОЛ</div><nav className="side-nav">{navItems.filter(item => item.href !== '/analytics' || user.role !== 'realtor').map(({ href, label, icon: Icon }) => <Link href={href} key={href} className={`side-link ${active === href ? 'side-active' : ''}`} data-testid={`link-nav-${href.slice(1)}`}><Icon size={17} /><span>{label}</span>{active === href && <span className="active-rule" />}</Link>)}</nav><div className="sidebar-bottom"><Link href="/" className="side-link public-link"><ArrowRight size={16} /><span>Публичный каталог</span></Link><div className="user-card"><div className="user-avatar">{user.name.split(' ').map(s => s[0]).slice(0, 2).join('')}</div><div className="user-meta"><strong data-testid="text-current-user">{user.name}</strong><span>{roleName[user.role]}{user.agency ? ` · ${user.agency}` : ''}</span></div><button className="logout-button" aria-label="Выйти" data-testid="button-logout" onClick={() => logout.mutate(undefined, { onSuccess: () => { client.invalidateQueries({ queryKey: getGetCrmSessionQueryKey() }); setLocation('/login'); } })}><LogOut size={16} /></button></div></div></aside><div className="workspace-main"><header className="workspace-topbar"><div className="crumbs"><span>ИртышДев</span><ChevronRight size={13} /><strong>{navItems.find(n => n.href === active)?.label || 'Рабочая область'}</strong></div><div className="topbar-right"><span className="server-state"><i /> Данные актуальны</span><span className="topbar-date">ОМСК · {new Intl.DateTimeFormat('ru-RU', { weekday: 'short', day: 'numeric', month: 'long' }).format(new Date())}</span><div className="user-avatar small-avatar">{user.name.split(' ').map(s => s[0]).slice(0, 2).join('')}</div></div></header><main className="workspace-content">{children}</main></div></div>;
}

function LoginPage() {
  const { data: session } = useGetCrmSession();
  const login = useLoginCrmDemo();
  const [, setLocation] = useLocation();
  const [role, setRole] = useState<CrmRole>('manager');
  const [password, setPassword] = useState('DemoOmsk2026!');
  const [error, setError] = useState('');
  useEffect(() => { if (session?.authenticated) setLocation('/dashboard'); }, [session?.authenticated, setLocation]);
  const submit = (event: FormEvent) => {
    event.preventDefault();
    setError('');
    login.mutate({ data: { role, password } }, { onSuccess: () => { queryClient.invalidateQueries({ queryKey: getGetCrmSessionQueryKey() }); setLocation('/dashboard'); }, onError: () => setError('Не удалось войти. Проверьте выбранную роль и пароль демонстрационного доступа.') });
  };
  return <div className="login-page"><div className="login-side"><Link href="/" className="brand-mark"><span className="brand-symbol"><Building2 size={18} /></span><span>ИРТЫШ<span className="brand-light">ДЕВ</span><small>ДЕВЕЛОПМЕНТ · ОМСК</small></span></Link><div className="login-side-copy"><div className="eyebrow light-eyebrow">ПАРТНЁРСКАЯ ПЛАТФОРМА</div><h1>Продажи<br /><em>в ясном фокусе.</em></h1><p>Единое пространство для работы с объектами, клиентами и сделками ИртышДев.</p><div className="login-footnote"><span className="live-dot" /> CRM · СЕССИЯ ЗАЩИЩЕНА</div></div><ArchitectureArt /></div><div className="login-form-side"><div className="login-form-wrap"><div className="eyebrow">ДЕМО-ДОСТУП</div><h2>Вход в рабочее пространство</h2><p>Выберите роль, чтобы посмотреть CRM в действии.</p><form className="form-stack" onSubmit={submit}><Field label="Ваша роль"><select value={role} onChange={e => setRole(e.target.value as CrmRole)} data-testid="select-demo-role"><option value="admin">Администратор</option><option value="manager">Менеджер</option><option value="realtor">Партнёрский риелтор</option></select></Field><Field label="Демо-пароль" hint="Пароль для тестового входа: DemoOmsk2026!"><input type="password" value={password} onChange={e => setPassword(e.target.value)} required autoComplete="current-password" data-testid="input-demo-password" /></Field>{error && <p className="form-error" role="alert" data-testid="status-login-error">{error}</p>}<Button type="submit" testId="button-login" disabled={login.isPending}>{login.isPending ? 'Входим…' : 'Войти в CRM'} <ArrowRight size={15} /></Button></form><div className="login-safe"><ShieldCheck size={16} /><span>Демонстрационный режим · изменения сохраняются в проектных данных</span></div><Link href="/" className="back-link"><ArrowRight size={14} /> Вернуться в каталог</Link></div></div></div>;
}

function StatCard({ label, value, detail, icon: Icon, trend, accent = false }: { label: string; value: string; detail: string; icon: ElementType; trend?: string; accent?: boolean }) {
  return <article className={`stat-card ${accent ? 'stat-accent' : ''}`}><div className="stat-top"><span>{label}</span><span className="stat-icon"><Icon size={17} /></span></div><strong className="stat-value" data-testid={`metric-${label.toLowerCase().replace(/[^a-zа-я0-9]+/gi, '-')}`}>{value}</strong><div className="stat-foot">{trend ? <span className="trend-positive"><ArrowUpRight size={13} />{trend}</span> : <span>{detail}</span>}{trend && <span>{detail}</span>}</div></article>;
}

function DashboardPage() {
  const { data, isLoading, isError, refetch } = useGetCrmDashboardSummary();
  const { data: activities } = useGetCrmActivities();
  const { data: session } = useGetCrmSession();
  const role = session?.user?.role;
  return <Workspace active="/dashboard"><PageTitle eyebrow="ОБЗОР ПРОДАЖ · СЕГОДНЯ" title={`Добрый день${session?.user?.name ? `, ${session.user.name.split(' ')[0]}` : ''}.`} description={role === 'realtor' ? 'Ваши клиенты, фиксации и актуальный остаток проекта.' : 'Состояние продаж, бронирований и проектного остатка в одном месте.'} actions={<span className="live-pill"><i /> Данные обновляются</span>} />
    <QueryState loading={isLoading} error={isError} retry={() => refetch()}>{data && <><section className="stat-grid"><StatCard label="В продаже" value={number(data.inventory.available)} detail={`из ${number(data.inventory.total)} объектов`} icon={Building2} accent /><StatCard label="Активные брони" value={number(data.bookings.active)} detail={`${data.bookings.expiringSoon} истекают сегодня`} icon={CalendarClock} /><StatCard label="Сделки в работе" value={number(data.pipeline.activeDeals)} detail={compactMoney(data.pipeline.value)} icon={FileText} /><StatCard label="Продано за месяц" value={number(data.monthly.sold)} detail={`${data.monthly.reserved} объектов в резерве`} icon={Wallet} /></section><div className="dashboard-grid"><section className="panel inventory-panel"><div className="panel-head"><div><div className="eyebrow">ОСТАТОК ПРОЕКТА</div><h2>Структура портфеля</h2></div><Link href="/inventory" className="inline-link">Вся шахматка <ArrowRight size={14} /></Link></div><div className="inventory-summary"><div className="donut" style={{ '--fill': `${data.inventory.total ? data.inventory.sold / data.inventory.total * 100 : 0}%` } as CSSProperties}><div><strong>{number(data.inventory.total)}</strong><span>объектов</span></div></div><div className="inventory-legend"><Legend color="green" label="Свободно" value={data.inventory.available} total={data.inventory.total} /><Legend color="amber" label="Устный резерв" value={data.inventory.oralHold} total={data.inventory.total} /><Legend color="blue" label="Ипотека / бронь" value={data.inventory.paidHold} total={data.inventory.total} /><Legend color="gray" label="Продано" value={data.inventory.sold} total={data.inventory.total} /></div></div><div className="value-banner"><span>Стоимость остатка</span><strong>{compactMoney(data.inventory.remainingValue)}</strong><ArrowUpRight size={16} /></div></section><section className="panel activity-panel"><div className="panel-head"><div><div className="eyebrow">ПОСЛЕДНИЕ ДЕЙСТВИЯ</div><h2>Хронология</h2></div><Link href="/analytics" className="icon-link" aria-label="Перейти в аналитику" data-testid="link-activity-analytics"><MoreHorizontal size={18} /></Link></div><div className="activity-list">{(activities || data.recentActivities || []).slice(0, 5).map(item => <div className="activity-row" key={item.id} data-testid={`activity-${item.id}`}><div className="activity-dot"><Activity size={13} /></div><div><strong>{item.action}</strong><span>{item.subject}</span><small>{item.userName} · {date(item.createdAt)}</small></div></div>)}{(!activities || activities.length === 0) && data.recentActivities.length === 0 && <EmptyInline text="Пока нет недавних действий" />}</div></section></div><section className="lower-metrics"><div className="lower-metric"><span>Конверсия «показ → бронь»</span><strong>{data.pipeline.conversion}%</strong><div className="meter"><i style={{ width: `${Math.min(data.pipeline.conversion, 100)}%` }} /></div></div><div className="lower-metric"><span>Объём сделок в работе</span><strong>{compactMoney(data.pipeline.value)}</strong><span className="subtle">За текущий период</span></div><div className="lower-metric"><span>Ожидают действия сегодня</span><strong>{number(data.bookings.expiringSoon)}</strong><Link href="/bookings" className="inline-link">Открыть брони <ArrowRight size={13} /></Link></div></section></>}</QueryState>
  </Workspace>;
}

function Legend({ color, label, value, total }: { color: string; label: string; value: number; total: number }) {
  return <div className="legend-row"><i className={`legend-dot dot-${color}`} /><span>{label}</span><strong>{number(value)}</strong><div className="legend-track"><i className={`bar-${color}`} style={{ width: `${total ? value / total * 100 : 0}%` }} /></div></div>;
}

function EmptyInline({ text }: { text: string }) { return <div className="empty-inline">{text}</div>; }

function InventoryPage() {
  const client = useQueryClient();
  const { data: projects } = useGetCrmProjects();
  const [projectId, setProjectId] = useState('');
  const { data: properties, isLoading, isError, refetch } = useGetCrmProperties(projectId ? { projectId: Number(projectId) } : {});
  const [statusFilter, setStatusFilter] = useState('');
  const [kindFilter, setKindFilter] = useState('');
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [showCreate, setShowCreate] = useState(false);
  const [showIndex, setShowIndex] = useState(false);
  const [viewMode, setViewMode] = useState<'tiles' | 'floors'>('tiles');
  const [newPropertyType, setNewPropertyType] = useState<CrmProperty['type']>('apartment');
  const [showProjectForm, setShowProjectForm] = useState(false);
  const [editingProjectId, setEditingProjectId] = useState<number | null>(null);
  const propertyQuery = useGetCrmProperty(selectedId ?? 0, { query: { enabled: !!selectedId, queryKey: getGetCrmPropertyQueryKey(selectedId ?? 0) } });
  const booking = useCreateCrmBooking();
  const updateBooking = useUpdateCrmBooking();
  const updateProperty = useUpdateCrmProperty();
  const createProperty = useCreateCrmProperty();
  const createProject = useCreateCrmProject();
  const updateProject = useUpdateCrmProject();
  const indexPrices = useBulkIndexPrices();
  const uploadAsset = useUploadCrmAsset();
  const presentation = useCreatePropertyPresentation();
  const partnerLookup = useLookupPartnerByInn();
  const filtered = (properties || []).filter(p => (!statusFilter || p.status === statusFilter) && (!kindFilter || p.type === kindFilter));
  const sortedProperties = useMemo(
    () => [...filtered].sort((a, b) => propertyCodeCollator.compare(a.code, b.code)),
    [filtered],
  );
  const sectionGroups = useMemo(() => {
    const sections = new Map<string, Map<number | null, CrmProperty[]>>();
    sortedProperties.forEach(property => {
      const floors = sections.get(property.section) || new Map<number | null, CrmProperty[]>();
      const floorProperties = floors.get(property.floor) || [];
      floorProperties.push(property);
      floors.set(property.floor, floorProperties);
      sections.set(property.section, floors);
    });
    return [...sections.entries()]
      .sort(([a], [b]) => propertyCodeCollator.compare(a, b))
      .map(([section, floors]) => ({
        section,
        floors: [...floors.entries()].sort(([a], [b]) => (b ?? -1) - (a ?? -1)),
      }));
  }, [sortedProperties]);
  const invalidateInventory = (propertyId?: number) => {
    client.invalidateQueries({ queryKey: getGetCrmPropertiesQueryKey({}) });
    client.invalidateQueries({ queryKey: getGetCrmProjectsQueryKey() });
    client.invalidateQueries({ queryKey: getGetCrmDashboardSummaryQueryKey() });
    client.invalidateQueries({ queryKey: getGetCrmAnalyticsQueryKey() });
    client.invalidateQueries({ queryKey: getGetCrmActivitiesQueryKey() });
    if (propertyId) client.invalidateQueries({ queryKey: getGetCrmPropertyQueryKey(propertyId) });
  };
  const handleBooking = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!selectedId) return;
    const data = new FormData(event.currentTarget);
    booking.mutate({ data: { propertyId: selectedId, clientName: String(data.get('clientName')), kind: String(data.get('kind')) as 'oral' | 'paid' } }, { onSuccess: () => { invalidateInventory(selectedId); client.invalidateQueries({ queryKey: getGetCrmBookingsQueryKey() }); propertyQuery.refetch(); } });
  };
  const submitProperty = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const type = String(form.get('type')) as CrmProperty['type'];
    createProperty.mutate({ data: { projectId: Number(form.get('projectId')), type, code: String(form.get('code')), area: Number(form.get('area')), price: Number(form.get('price')), section: String(form.get('section')), floor: type === 'land' ? null : Number(form.get('floor') || 0) || null, rooms: type === 'land' ? null : Number(form.get('rooms') || 0) || null } }, { onSuccess: () => { setShowCreate(false); invalidateInventory(); } });
  };
  const downloadInventoryPresentation = (property: CrmProperty) => presentation.mutate({
    data: {
      propertyId: property.id,
      mortgageProgram: 'family',
      downPayment: Math.round(property.price * 0.2),
      termYears: 20,
    },
  }, {
    onSuccess: blob => downloadBlob(blob, `irtysh-${property.code}.pdf`),
  });
  const renderInventoryTile = (property: CrmProperty) => <button className={`unit-tile tile-${property.status} ${selectedId === property.id ? 'tile-selected' : ''}`} key={property.id} onClick={() => setSelectedId(property.id)} aria-label={`${property.code}, ${statusName[property.status]}, ${money(property.price)}`} data-testid={`tile-property-${property.id}`}><strong>{property.code}</strong><span>{areaText(property)}</span><small>{money(property.price)}</small></button>;
  const submitProject = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const projectData = { name: String(form.get('name')), address: String(form.get('address')), description: String(form.get('description')) };
    if (editingProjectId) {
      updateProject.mutate({ projectId: editingProjectId, data: projectData }, { onSuccess: () => { setShowProjectForm(false); setEditingProjectId(null); client.invalidateQueries({ queryKey: getGetCrmProjectsQueryKey() }); } });
    } else {
      createProject.mutate({ data: { ...projectData, kind: String(form.get('kind')) as 'residential' | 'cottage' } }, { onSuccess: project => { setShowProjectForm(false); setProjectId(String(project.id)); client.invalidateQueries({ queryKey: getGetCrmProjectsQueryKey() }); } });
    }
  };
  const currentProject = projects?.find(p => p.id === editingProjectId);
  return <Workspace active="/inventory"><PageTitle eyebrow="ЕДИНЫЙ ОСТАТОК" title="Объекты" description="Шахматка квартир и участков по проектам." actions={<><Button variant="outline" testId="button-open-index" onClick={() => setShowIndex(true)}><SlidersHorizontal size={15} /> Индексация</Button><Button variant="outline" testId="button-create-project" onClick={() => { setEditingProjectId(null); setShowProjectForm(true); }}><Plus size={15} /> Новый проект</Button>{projectId && <Button variant="outline" testId="button-edit-project" onClick={() => { setEditingProjectId(Number(projectId)); setShowProjectForm(true); }}>Настроить проект</Button>}<Button testId="button-create-property" onClick={() => setShowCreate(true)}><Plus size={16} /> Добавить объект</Button></>} />
    <div className="filter-bar"><label><span>Проект</span><select value={projectId} onChange={e => setProjectId(e.target.value)} data-testid="select-inventory-project"><option value="">Все проекты</option>{(projects || []).map(p => <option key={p.id} value={p.id}>{p.name}</option>)}</select></label><label><span>Статус</span><select value={statusFilter} onChange={e => setStatusFilter(e.target.value)} data-testid="select-inventory-status"><option value="">Все статусы</option>{Object.entries(statusName).map(([value, label]) => <option value={value} key={value}>{label}</option>)}</select></label><label><span>Тип объекта</span><select value={kindFilter} onChange={e => setKindFilter(e.target.value)} data-testid="select-inventory-kind"><option value="">Все типы</option><option value="apartment">Квартира</option><option value="house">Дом</option><option value="land">Участок</option></select></label><div className="filter-count"><Filter size={15} /> {number(filtered.length)} объектов</div></div>
     <div className="inventory-workspace"><section className="panel chess-panel"><div className="panel-head"><div><div className="eyebrow">ШАХМАТКА ПРОЕКТА</div><h2>{projects?.find(p => p.id === Number(projectId))?.name || 'Все корпуса'}</h2></div><div className="chess-tools"><span className="scale-note">Выберите объект</span><div className="view-toggle" role="group" aria-label="Вид шахматки"><button type="button" className={viewMode === 'tiles' ? 'view-toggle-active' : ''} aria-pressed={viewMode === 'tiles'} onClick={() => setViewMode('tiles')} data-testid="button-view-tiles">Плитка</button><button type="button" className={viewMode === 'floors' ? 'view-toggle-active' : ''} aria-pressed={viewMode === 'floors'} onClick={() => setViewMode('floors')} data-testid="button-view-floors">По этажам</button></div></div></div><QueryState loading={isLoading} error={isError} retry={() => refetch()}>{filtered.length ? viewMode === 'tiles' ? <div className="unit-grid">{sortedProperties.map(renderInventoryTile)}</div> : <div className="floor-chess">{sectionGroups.map(group => <section className="chess-section" key={group.section}><h3>{group.section}</h3>{group.floors.map(([floor, units]) => <div className="floor-row" key={`${group.section}-${floor ?? 'ground'}`}><strong className="floor-label">{floor === null ? 'Без этажа' : `${floor} этаж`}</strong><div className="floor-units">{units.map(renderInventoryTile)}</div></div>)}</section>)}</div> : <div className="empty-state"><div className="empty-icon"><Layers3 size={21} /></div><strong>Объекты не найдены</strong><span>Попробуйте изменить фильтр или добавьте объект.</span><Button variant="outline" testId="button-add-first-property" onClick={() => setShowCreate(true)}>Добавить объект</Button></div>}</QueryState><div className="chess-legend">{Object.entries(statusName).map(([s, label]) => <span key={s}><i className={`legend-dot dot-${s === 'available' ? 'green' : s === 'oral_hold' ? 'amber' : s === 'paid_hold' ? 'blue' : 'gray'}`} />{label}</span>)}</div></section>
       <aside className="panel property-detail-panel">{selectedId ? propertyQuery.isLoading ? <Skeleton rows={5} /> : propertyQuery.isError ? <QueryState loading={false} error retry={() => propertyQuery.refetch()}><></></QueryState> : propertyQuery.data ? <PropertyDetail property={propertyQuery.data} presentation={presentation} onDownloadPresentation={downloadInventoryPresentation} onRefresh={() => { invalidateInventory(selectedId); client.invalidateQueries({ queryKey: getGetCrmBookingsQueryKey() }); }} bookingMutation={booking} updateBooking={updateBooking} updateProperty={updateProperty} uploadAsset={uploadAsset} createBooking={handleBooking} /> : null : <div className="detail-placeholder"><div className="detail-placeholder-icon"><Building2 size={24} /></div><div className="eyebrow">КАРТОЧКА ОБЪЕКТА</div><strong>Выберите квартиру<br />или участок</strong><span>Здесь появятся параметры, история стоимости и быстрые действия.</span><div className="placeholder-hatch" /></div>}</aside>
    </div>
    {showCreate && <Modal title="Новый объект" eyebrow="ДОБАВЛЕНИЕ В ОСТАТОК" close={() => setShowCreate(false)}><form className="form-stack" onSubmit={submitProperty}><Field label="Проект"><select name="projectId" required defaultValue={projects?.[0]?.id} data-testid="input-new-project">{(projects || []).map(p => <option value={p.id} key={p.id}>{p.name}</option>)}</select></Field><div className="form-two"><Field label="Код объекта"><input name="code" required placeholder="Секция 1 · 24" data-testid="input-new-code" /></Field><Field label="Тип"><select name="type" value={newPropertyType} onChange={e => setNewPropertyType(e.target.value as CrmProperty['type'])} data-testid="select-new-type"><option value="apartment">Квартира</option><option value="house">Дом</option><option value="land">Участок</option></select></Field></div><div className="form-two"><Field label={`Площадь, ${newPropertyType === 'land' ? 'сот.' : 'м²'}`}><input name="area" type="number" min="0.01" step="0.01" required data-testid="input-new-area" /></Field><Field label="Цена, ₽"><input name="price" type="number" min="1" required data-testid="input-new-price" /></Field></div><div className="form-two"><Field label="Секция / корпус"><input name="section" required data-testid="input-new-section" /></Field>{newPropertyType !== 'land' && <Field label="Этаж"><input name="floor" type="number" min="0" data-testid="input-new-floor" /></Field>}</div>{newPropertyType !== 'land' && <Field label="Комнаты"><input name="rooms" type="number" min="0" max="6" data-testid="input-new-rooms" /></Field>}<Button type="submit" testId="button-submit-property" disabled={createProperty.isPending}>{createProperty.isPending ? 'Добавляем…' : 'Добавить объект'} <ArrowRight size={15} /></Button></form></Modal>}
    {showIndex && <Modal title="Индексация стоимости" eyebrow="МАССОВОЕ ИЗМЕНЕНИЕ" close={() => setShowIndex(false)}><p className="modal-copy">Измените цену объектов проекта. Можно затронуть только свободные квартиры.</p><form className="form-stack" onSubmit={e => { e.preventDefault(); const f = new FormData(e.currentTarget); indexPrices.mutate({ data: { projectId: Number(f.get('projectId')), percent: Number(f.get('percent')), onlyAvailable: f.get('onlyAvailable') === 'on' } }, { onSuccess: () => { setShowIndex(false); invalidateInventory(); } }); }}><Field label="Проект"><select name="projectId" required defaultValue={projects?.[0]?.id} data-testid="select-index-project">{(projects || []).map(p => <option key={p.id} value={p.id}>{p.name}</option>)}</select></Field><Field label="Изменение, %"><input name="percent" type="number" step="0.1" min="-50" max="100" required placeholder="Например, 3.5" data-testid="input-index-percent" /></Field><label className="checkbox-field"><input name="onlyAvailable" type="checkbox" defaultChecked data-testid="check-index-available" /> Только свободные объекты</label><Button type="submit" testId="button-submit-index" disabled={indexPrices.isPending}>{indexPrices.isPending ? 'Обновляем…' : 'Применить изменения'} <ArrowRight size={15} /></Button></form></Modal>}
    {showProjectForm && <Modal title={editingProjectId ? 'Параметры проекта' : 'Новый проект'} eyebrow={editingProjectId ? 'РЕДАКТИРОВАНИЕ ПРОЕКТА' : 'ДОБАВЛЕНИЕ ПРОЕКТА'} close={() => { setShowProjectForm(false); setEditingProjectId(null); }}><form className="form-stack" onSubmit={submitProject}><Field label="Название"><input name="name" required minLength={2} defaultValue={currentProject?.name || ''} placeholder="Например, Иртышский берег" data-testid="input-project-name" /></Field>{!editingProjectId && <Field label="Тип проекта"><select name="kind" data-testid="select-project-kind"><option value="residential">Жилой комплекс</option><option value="cottage">Коттеджный посёлок</option></select></Field>}<Field label="Адрес"><input name="address" required minLength={4} defaultValue={currentProject?.address || ''} placeholder="Омск, улица…" data-testid="input-project-address" /></Field><Field label="Описание"><textarea name="description" rows={4} required minLength={4} defaultValue={currentProject?.description || ''} placeholder="Коротко о проекте" data-testid="input-project-description" /></Field><Button type="submit" testId="button-submit-project" disabled={createProject.isPending || updateProject.isPending}>{createProject.isPending || updateProject.isPending ? 'Сохраняем…' : editingProjectId ? 'Сохранить изменения' : 'Создать проект'} <ArrowRight size={15} /></Button></form></Modal>}
    {partnerLookup.isSuccess && <Modal title={partnerLookup.data.name} eyebrow="ПРОВЕРКА ПАРТНЁРА" close={() => partnerLookup.reset()}><p className="modal-copy">{partnerLookup.data.address}<br />ИНН {partnerLookup.data.inn} · Директор: {partnerLookup.data.director}</p><Button variant="outline" testId="button-close-partner" onClick={() => partnerLookup.reset()}>Закрыть</Button></Modal>}
    <div className="partner-lookup"><span>Проверить агентство по ИНН</span><form onSubmit={e => { e.preventDefault(); const inn = String(new FormData(e.currentTarget).get('inn')); partnerLookup.mutate({ data: { inn } }); }}><input name="inn" minLength={10} maxLength={12} placeholder="ИНН компании" aria-label="ИНН партнёра" data-testid="input-partner-inn" /><Button variant="outline" testId="button-lookup-partner" disabled={partnerLookup.isPending}>{partnerLookup.isPending ? 'Проверяем…' : 'Проверить'}</Button></form></div>
    {selectedId && uploadAsset.isSuccess && <div className="toast-message" role="status" data-testid="status-upload-success">Файл загружен: {uploadAsset.data.fileName}<button onClick={() => uploadAsset.reset()} data-testid="button-dismiss-upload"><X size={14} /></button></div>}
  </Workspace>;
}

function PropertyDetail({ property, presentation, onDownloadPresentation, bookingMutation, updateBooking, updateProperty, uploadAsset, createBooking, onRefresh }: {
  property: CrmProperty & { priceHistory: { price: number; changedAt: string; changedBy: string }[]; currentBooking: { id: number; clientName: string; kind: string; status: string; expiresAt: string | null } | null };
  presentation: ReturnType<typeof useCreatePropertyPresentation>; onDownloadPresentation: (property: CrmProperty) => void;
  onRefresh: () => void; bookingMutation: ReturnType<typeof useCreateCrmBooking>; updateBooking: ReturnType<typeof useUpdateCrmBooking>;
  updateProperty: ReturnType<typeof useUpdateCrmProperty>; uploadAsset: ReturnType<typeof useUploadCrmAsset>; createBooking: (event: FormEvent<HTMLFormElement>) => void;
}) {
  return <div className="property-detail">
    <div className="detail-top"><span className="eyebrow">ОБЪЕКТ · {property.section}</span><span className={statusClass(property.status)}>{statusName[property.status]}</span></div>
    <h2>{property.code}</h2>
    <div className="detail-price">{money(property.price)}</div>
    <span className="detail-per-sqm">{number(property.pricePerUnit)} ₽ за {property.areaUnit === 'сот.' ? 'сотку' : 'м²'}</span>
    <div className="detail-specs">
      <div><span>Площадь</span><strong>{areaText(property)}</strong></div>
      <div><span>Комнат</span><strong>{property.rooms === 0 ? 'Студия' : property.rooms ?? '—'}</strong></div>
      <div><span>Этаж</span><strong>{property.floor ?? '—'}</strong></div>
      <div><span>Тип</span><strong>{propertyTypeName[property.type]}</strong></div>
    </div>
    <div className="detail-project"><span>ПРОЕКТ</span><strong>{property.projectName}</strong></div>
    <figure className="detail-project-photo">
      <img src={projectPhoto(property.projectName)} alt={`Архитектурная визуализация проекта «${property.projectName}»`} loading="lazy" decoding="async" width={1200} height={900} />
    </figure>
    <figure className="detail-plan-preview">
      <img src={property.planUrl || '/api/irtyshdev/media/images/plan-1k.png'} alt={`Планировка объекта ${property.code}`} loading="lazy" decoding="async" width={800} height={600} />
      <figcaption>Планировка объекта · {property.code}</figcaption>
    </figure>
    {property.currentBooking && <div className="booking-callout"><CalendarClock size={16} /><div><strong>{property.currentBooking.clientName}</strong><span>{property.currentBooking.kind === 'oral' ? 'Устный резерв' : 'Ипотечная бронь'} · до {date(property.currentBooking.expiresAt)}</span></div></div>}
    <div className="detail-actions">
      <Button variant="outline" testId={`button-property-presentation-${property.id}`} onClick={() => onDownloadPresentation(property)} disabled={presentation.isPending}>{presentation.isPending ? 'Готовим PDF…' : <><Download size={14} /> Скачать PDF-презентацию</>}</Button>
      {property.status === 'available' && <form className="booking-form" onSubmit={createBooking}><Field label="Клиент для брони"><input name="clientName" required minLength={2} placeholder="Имя клиента" data-testid="input-booking-client" /></Field><Field label="Тип брони"><select name="kind" data-testid="select-booking-kind"><option value="oral">Устный резерв · 72 часа</option><option value="paid">Ипотечная бронь · 14 дней</option></select></Field><Button type="submit" testId="button-create-booking" disabled={bookingMutation.isPending}>{bookingMutation.isPending ? 'Оформляем…' : 'Забронировать'} <ArrowRight size={14} /></Button></form>}
      {property.status === 'oral_hold' && <Button testId="button-mark-paid" disabled={updateBooking.isPending} onClick={() => property.currentBooking && updateBooking.mutate({ bookingId: property.currentBooking.id, data: { action: 'convert_to_paid' } }, { onSuccess: onRefresh })}>{updateBooking.isPending ? 'Обновляем…' : 'Перевести в ипотеку'}</Button>}
      {property.status !== 'sold' && <Button variant="outline" testId="button-mark-sold" onClick={() => { if (confirm(`Отметить объект ${property.code} как проданный?`)) updateProperty.mutate({ propertyId: property.id, data: { status: 'sold' } }, { onSuccess: onRefresh }); }}>Отметить проданной</Button>}
    </div>
    <div className="history-block"><div className="eyebrow">ИСТОРИЯ ЦЕНЫ</div>{property.priceHistory.length ? property.priceHistory.slice(0, 3).map((item, index) => <div className="history-row" key={`${item.changedAt}-${index}`}><span>{date(item.changedAt)}</span><strong>{money(item.price)}</strong><small>{item.changedBy}</small></div>) : <EmptyInline text="Изменений пока не было" />}</div>
    <label className="upload-control"><input type="file" accept="image/jpeg,image/png,image/webp" onChange={e => { const file = e.target.files?.[0]; if (file) uploadAsset.mutate({ data: { propertyId: property.id, file } }); }} data-testid="input-property-asset" /><span><Download size={14} /> {uploadAsset.isPending ? 'Загружаем файл…' : 'Загрузить планировку или рендер'}</span></label>
    <p className="upload-note">JPG, PNG или WebP · до 8 МБ</p>
  </div>;
}

function Modal({ children, title, eyebrow, close }: { children: ReactNode; title: string; eyebrow: string; close: () => void }) {
  return <div className="modal-backdrop" role="presentation" onMouseDown={e => { if (e.target === e.currentTarget) close(); }}><section className="modal-card" role="dialog" aria-modal="true" aria-labelledby="modal-title"><div className="modal-head"><div><div className="eyebrow">{eyebrow}</div><h2 id="modal-title">{title}</h2></div><button className="icon-button" onClick={close} aria-label="Закрыть окно" data-testid="button-close-modal"><X size={18} /></button></div>{children}</section></div>;
}

function BookingsPage() {
  const client = useQueryClient();
  const { data: bookings, isLoading, isError, refetch } = useGetCrmBookings();
  const { data: session } = useGetCrmSession();
  const update = useUpdateCrmBooking();
  const contract = useCreateBookingContract();
  const [filter, setFilter] = useState('active');
  const canManageBookings = session?.user?.role !== 'realtor';
  const filtered = (bookings || []).filter(b => filter === 'all' || b.status === filter);
  const action = (id: number, kind: 'extend' | 'convert_to_paid' | 'release') => update.mutate({ bookingId: id, data: { action: kind } }, { onSuccess: () => { client.invalidateQueries({ queryKey: getGetCrmBookingsQueryKey() }); client.invalidateQueries({ queryKey: getGetCrmPropertiesQueryKey({}) }); client.invalidateQueries({ queryKey: getGetCrmDashboardSummaryQueryKey() }); client.invalidateQueries({ queryKey: getGetCrmAnalyticsQueryKey() }); client.invalidateQueries({ queryKey: getGetCrmActivitiesQueryKey() }); } });
  const downloadContract = (id: number, code: string) => contract.mutate({ data: { bookingId: id } }, { onSuccess: blob => { const url = URL.createObjectURL(blob); const anchor = document.createElement('a'); anchor.href = url; anchor.download = `booking-${code}.pdf`; anchor.click(); URL.revokeObjectURL(url); client.invalidateQueries({ queryKey: getGetCrmActivitiesQueryKey() }); } });
  return <Workspace active="/bookings"><PageTitle eyebrow="РЕЗЕРВИРОВАНИЕ" title="Бронирования" description="Сроки, клиенты и следующие действия по каждому резерву." actions={<span className="live-pill"><i /> {bookings?.filter(b => b.status === 'active').length ?? 0} активных</span>} /><div className="tabs-line" role="tablist">{[['active', 'Активные'], ['expired', 'Истёкшие'], ['all', 'Все записи']].map(([key, label]) => <button key={key} onClick={() => setFilter(key)} className={`tab-button ${filter === key ? 'tab-current' : ''}`} role="tab" aria-selected={filter === key} data-testid={`tab-bookings-${key}`}>{label}<span>{key === 'all' ? bookings?.length || 0 : bookings?.filter(b => b.status === key).length || 0}</span></button>)}</div><QueryState loading={isLoading} error={isError} retry={() => refetch()}>{filtered.length ? <div className="table-shell"><table className="data-table booking-table"><thead><tr><th>ОБЪЕКТ</th><th>КЛИЕНТ</th><th>ТИП</th><th>СОЗДАНА</th><th>СРОК</th><th>СТАТУС</th><th>ДЕЙСТВИЯ</th></tr></thead><tbody>{filtered.map(item => <tr key={item.id} data-testid={`row-booking-${item.id}`}><td><strong className="mono">{item.propertyCode}</strong><small>{item.realtorName || item.createdBy}</small></td><td>{item.clientName}</td><td><span className={`type-chip ${item.kind}`}>{item.kind === 'oral' ? 'Устная' : 'Ипотечная'}</span></td><td>{date(item.createdAt)}</td><td className={item.status === 'active' && item.expiresAt && new Date(item.expiresAt).getTime() - Date.now() < 12 * 3600000 ? 'deadline urgent' : 'deadline'}>{date(item.expiresAt)}</td><td><span className={`status-label ${item.status}`}>{item.status === 'active' ? 'Активна' : item.status === 'expired' ? 'Истекла' : item.status === 'released' ? 'Снята' : 'Переведена в сделку'}</span></td><td>{item.status === 'active' && canManageBookings ? <div className="row-actions"><button onClick={() => action(item.id, 'extend')} disabled={update.isPending} data-testid={`button-extend-booking-${item.id}`}>Продлить</button><button onClick={() => action(item.id, 'convert_to_paid')} disabled={update.isPending} data-testid={`button-convert-booking-${item.id}`}>Ипотека</button><button onClick={() => downloadContract(item.id, item.propertyCode)} disabled={contract.isPending} data-testid={`button-booking-contract-${item.id}`}>{contract.isPending ? 'Готовим…' : 'Договор'}</button><button className="action-danger" onClick={() => { if (confirm(`Снять бронь ${item.propertyCode}?`)) action(item.id, 'release'); }} disabled={update.isPending} data-testid={`button-release-booking-${item.id}`}>Снять</button></div> : item.status === 'active' && item.kind === 'oral' ? <button className="booking-contract-button" onClick={() => downloadContract(item.id, item.propertyCode)} disabled={contract.isPending} data-testid={`button-booking-contract-${item.id}`}>{contract.isPending ? 'Готовим…' : 'Договор'}</button> : <span className="subtle">—</span>}</td></tr>)}</tbody></table></div> : <div className="empty-state"><div className="empty-icon"><CalendarClock size={22} /></div><strong>{filter === 'active' ? 'Активных броней нет' : 'Записей не найдено'}</strong><span>Новые бронирования появятся здесь после выбора объекта.</span><Link href="/inventory" className="button button-outline">Открыть шахматку <ArrowRight size={14} /></Link></div>}</QueryState></Workspace>;
}

function ClientsPage() {
  const client = useQueryClient();
  const { data: clients, isLoading, isError, refetch } = useGetCrmClients();
  const { data: fixations } = useGetCrmFixations();
  const check = useCheckClientFixation();
  const create = useCreateClientFixation();
  const [search, setSearch] = useState('');
  const [name, setName] = useState('');
  const [phone, setPhone] = useState('');
  const [comment, setComment] = useState('');
  const [checkResult, setCheckResult] = useState<{ available: boolean; matchDate: string | null; ownerType: string | null } | null>(null);
  const [message, setMessage] = useState('');
  const filtered = (clients || []).filter(c => `${c.name} ${c.phoneDisplay} ${c.ownerName}`.toLowerCase().includes(search.toLowerCase()));
  const runCheck = (event: FormEvent) => { event.preventDefault(); check.mutate({ data: { clientName: name, phoneOrLast4: phone, comment } }, { onSuccess: result => setCheckResult(result), onError: () => setMessage('Не удалось проверить клиента. Проверьте данные и повторите.') }); };
  const createFix = () => create.mutate({ data: { clientName: name, phoneOrLast4: phone, comment } }, { onSuccess: () => { setMessage('Фиксация создана на 30 дней.'); setCheckResult(null); setName(''); setPhone(''); setComment(''); client.invalidateQueries({ queryKey: getGetCrmFixationsQueryKey() }); client.invalidateQueries({ queryKey: getGetCrmClientsQueryKey() }); client.invalidateQueries({ queryKey: getGetCrmActivitiesQueryKey() }); } });
  return <Workspace active="/clients"><PageTitle eyebrow="КЛИЕНТСКАЯ БАЗА" title="Клиенты и фиксации" description="Защитите партнёрскую работу: проверьте клиента до регистрации." actions={<span className="fixation-stamp"><ShieldCheck size={15} /> Фиксация действует 30 дней</span>} />
    <div className="clients-top-grid"><section className="panel fixation-panel"><div className="panel-head"><div><div className="eyebrow">НОВАЯ ФИКСАЦИЯ</div><h2>Проверка клиента</h2></div><div className="stamp-icon"><ShieldCheck size={19} /></div></div><form className="form-stack" onSubmit={runCheck}><div className="form-two"><Field label="Имя клиента"><input value={name} onChange={e => setName(e.target.value)} required minLength={2} placeholder="ФИО клиента" data-testid="input-fixation-name" /></Field><Field label="Телефон или последние 4 цифры"><input value={phone} onChange={e => setPhone(e.target.value)} required minLength={4} placeholder="+7 или 4821" data-testid="input-fixation-phone" /></Field></div><Field label="Комментарий"><input value={comment} onChange={e => setComment(e.target.value)} placeholder="Источник обращения, пожелания" data-testid="input-fixation-comment" /></Field><Button type="submit" testId="button-check-fixation" disabled={check.isPending}>{check.isPending ? 'Проверяем…' : <><Search size={15} /> Проверить уникальность</>}</Button></form>{checkResult && <div className={`check-result ${checkResult.available ? 'check-available' : 'check-conflict'}`} role="status" data-testid="status-fixation-check"><div>{checkResult.available ? <Check size={17} /> : <ShieldCheck size={17} />}</div><div><strong>{checkResult.available ? 'Клиент доступен для фиксации' : 'Клиент уже закреплён'}</strong><span>{checkResult.available ? 'После регистрации клиент будет закреплён за вами на 30 дней.' : `Запись от ${date(checkResult.matchDate)} · ${checkResult.ownerType === 'realtor' ? 'партнёрский риелтор' : 'сотрудник проекта'}`}</span></div>{checkResult.available && <Button testId="button-create-fixation" onClick={createFix} disabled={create.isPending}>{create.isPending ? 'Фиксируем…' : 'Зафиксировать'}</Button>}</div>}</section><aside className="fixation-explainer"><div className="eyebrow">ПРАВИЛО ПРОЕКТА</div><div className="rule-number">30<span>дней</span></div><h3>Клиент закрепляется за партнёром.</h3><p>Проверьте запись до первого контакта. Фиксацию можно продлить новой проверкой после окончания срока.</p><div className="rule-divider" /><span><Check size={14} /> Проверка по телефону и имени</span><span><Check size={14} /> История доступна команде</span></aside></div>
    {message && <div className="inline-notice" role="status" data-testid="status-client-message">{message}<button onClick={() => setMessage('')} aria-label="Закрыть" data-testid="button-dismiss-client-message"><X size={14} /></button></div>}
    <section className="panel client-table-panel"><div className="panel-head"><div><div className="eyebrow">ЗАКРЕПЛЁННЫЕ КЛИЕНТЫ</div><h2>Клиентская база <span className="count-pill">{clients?.length || 0}</span></h2></div><label className="search-field compact-search"><Search size={15} /><input value={search} onChange={e => setSearch(e.target.value)} placeholder="Имя или телефон" data-testid="input-clients-search" /></label></div><QueryState loading={isLoading} error={isError} retry={() => refetch()}>{filtered.length ? <div className="table-shell"><table className="data-table"><thead><tr><th>КЛИЕНТ</th><th>ВЛАДЕЛЕЦ ФИКСАЦИИ</th><th>РОЛЬ</th><th>ДЕЙСТВУЕТ ДО</th><th>СОСТОЯНИЕ</th></tr></thead><tbody>{filtered.map(c => <tr key={c.id} data-testid={`row-client-${c.id}`}><td><strong>{c.name}</strong><small>{c.phoneDisplay}</small></td><td>{c.ownerName}</td><td>{roleName[c.ownerRole]}</td><td>{date(c.fixationUntil)}</td><td><span className={`status-label ${c.fixationUntil && new Date(c.fixationUntil) > new Date() ? 'active' : 'expired'}`}>{c.fixationUntil && new Date(c.fixationUntil) > new Date() ? 'Активна' : 'Истекла'}</span></td></tr>)}</tbody></table></div> : <div className="empty-state compact-empty"><div className="empty-icon"><Users size={20} /></div><strong>Клиенты пока не зарегистрированы</strong><span>Создайте первую фиксацию после проверки уникальности.</span></div>}</QueryState></section>
    <section className="panel fixation-history"><div className="panel-head"><div><div className="eyebrow">ПАРТНЁРСКАЯ АКТИВНОСТЬ</div><h2>Фиксации за 30 дней</h2></div><span className="subtle">Последние регистрации</span></div>{fixations?.length ? <div className="fixation-strip">{fixations.slice(0, 6).map((f, i) => <div className="fixation-mini" key={f.id} data-testid={`fixation-${f.id}`}><span className="mini-index">{String(i + 1).padStart(2, '0')}</span><strong>{f.clientName}</strong><span>{f.realtorName} · {f.agency}</span><small>до {date(f.expiresAt)}</small></div>)}</div> : <EmptyInline text="Активных фиксаций за этот период нет" />}</section>
  </Workspace>;
}

function DealsPage() {
  const client = useQueryClient();
  const { data: deals, isLoading, isError, refetch } = useGetCrmDeals();
  const { data: properties } = useGetCrmProperties({});
  const { data: session } = useGetCrmSession();
  const create = useCreateCrmDeal();
  const update = useUpdateCrmDeal();
  const [selectedDeal, setSelectedDeal] = useState<number | null>(null);
  const [createOpen, setCreateOpen] = useState(false);
  const [stageFilter, setStageFilter] = useState('all');
  const stages = stageOrder.filter(stage => stage !== 'closed');
  const visible = (deals || []).filter(d => stageFilter === 'all' || d.stage === stageFilter);
  const refreshDeals = () => {
    client.invalidateQueries({ queryKey: getGetCrmDealsQueryKey() });
    client.invalidateQueries({ queryKey: getGetCrmDashboardSummaryQueryKey() });
    client.invalidateQueries({ queryKey: getGetCrmAnalyticsQueryKey() });
    client.invalidateQueries({ queryKey: getGetCrmActivitiesQueryKey() });
  };
  const updateStage = (id: number, stage: DealStage) => update.mutate({ dealId: id, data: { stage } }, { onSuccess: refreshDeals });
  const approveCommission = (id: number) => update.mutate({ dealId: id, data: { commissionApproved: true } }, { onSuccess: refreshDeals });
  const awaitingApproval = (deals || []).filter(deal => !deal.commissionApproved);
  const isAdmin = session?.user?.role === 'admin';
  return <Workspace active="/deals">
    <PageTitle eyebrow="ВОРОНКА ПРОДАЖ" title="Сделки" description="От первого контакта до подписанного договора." actions={<Button testId="button-create-deal" onClick={() => setCreateOpen(true)}><Plus size={15} /> Новая сделка</Button>} />
    <div className="pipeline-overview"><div className="pipeline-total"><span>СДЕЛОК В РАБОТЕ</span><strong>{deals?.filter(d => d.stage !== 'closed').length || 0}</strong></div><div className="pipeline-value"><span>Потенциальный объём</span><strong>{compactMoney(deals?.filter(d => d.stage !== 'closed').reduce((sum, d) => sum + d.amount, 0) || 0)}</strong></div><div className="pipeline-progress"><div className="eyebrow">ЭТАПЫ ВОРОНКИ</div><div className="stage-bars">{stages.map(stage => <div className="stage-col" key={stage}><span style={{ height: `${Math.max(8, (deals?.filter(d => d.stage === stage).length || 0) * 14)}px` }} /><small>{deals?.filter(d => d.stage === stage).length || 0}</small></div>)}</div><div className="stage-labels">{stages.map(s => <span key={s}>{stageName[s].split(' ')[0]}</span>)}</div></div></div>
    {isAdmin && awaitingApproval.length > 0 && <section className="panel commission-queue"><div className="panel-head"><div><div className="eyebrow">НУЖНО РЕШЕНИЕ</div><h2>Комиссии к согласованию <span className="count-pill">{awaitingApproval.length}</span></h2></div><span className="subtle">Только администратор может подтвердить комиссию</span></div><div className="commission-rows">{awaitingApproval.map(deal => <div className="commission-row" key={deal.id} data-testid={`commission-review-${deal.id}`}><div><strong>{deal.clientName}</strong><span>{deal.propertyCode} · {deal.realtorName}</span></div><strong className="commission-row-value">{money(deal.amount * deal.commissionPercent / 100)}</strong><Button variant="outline" testId={`button-approve-commission-${deal.id}`} disabled={update.isPending} onClick={() => approveCommission(deal.id)}><Check size={14} /> Согласовать</Button></div>)}</div></section>}
    <div className="filter-strip"><span>Этап:</span><button onClick={() => setStageFilter('all')} className={stageFilter === 'all' ? 'filter-active' : ''} data-testid="filter-deals-all">Все</button>{stageOrder.map(stage => <button key={stage} onClick={() => setStageFilter(stage)} className={stageFilter === stage ? 'filter-active' : ''} data-testid={`filter-deals-${stage}`}>{stageName[stage]}</button>)}</div>
    <QueryState loading={isLoading} error={isError} retry={() => refetch()}>{visible.length ? <div className="deal-list">{visible.map(deal => <article className={`deal-card ${selectedDeal === deal.id ? 'deal-selected' : ''}`} key={deal.id} data-testid={`card-deal-${deal.id}`}><button className="deal-main" onClick={() => setSelectedDeal(selectedDeal === deal.id ? null : deal.id)} data-testid={`button-open-deal-${deal.id}`}><span className="deal-stage-no">{String(stageOrder.indexOf(deal.stage) + 1).padStart(2, '0')}</span><span className="deal-person"><strong>{deal.clientName}</strong><small>{deal.realtorName} · обновлена {date(deal.updatedAt)}</small></span><span className="deal-property mono">{deal.propertyCode}</span><span className="deal-amount">{money(deal.amount)}<small>комиссия {deal.commissionPercent}% · {deal.commissionApproved ? 'согласована' : 'на проверке'}</small></span><span className={`stage-chip stage-${deal.stage}`}>{stageName[deal.stage]}</span><ChevronDown size={16} /></button>{selectedDeal === deal.id && <div className="deal-expanded"><div className="deal-stepper">{stageOrder.map((stage, index) => <button key={stage} className={`step ${stageOrder.indexOf(deal.stage) >= index ? 'step-done' : ''} ${deal.stage === stage ? 'step-current' : ''}`} onClick={() => updateStage(deal.id, stage)} disabled={update.isPending} data-testid={`button-stage-${deal.id}-${stage}`}><span>{stageOrder.indexOf(deal.stage) > index ? <Check size={13} /> : index + 1}</span>{stageName[stage]}</button>)}</div><div className="commission-inline"><div><span>Комиссия · {deal.commissionPercent}%</span><strong>{money(deal.amount * deal.commissionPercent / 100)}</strong></div><span className={`status-label ${deal.commissionApproved ? 'active' : 'expired'}`}>{deal.commissionApproved ? 'Согласована' : 'Ожидает согласования'}</span>{isAdmin && !deal.commissionApproved && <Button variant="outline" testId={`button-approve-expanded-${deal.id}`} disabled={update.isPending} onClick={() => approveCommission(deal.id)}><Check size={14} /> Подтвердить</Button>}</div><div className="deal-history"><div className="eyebrow">ИСТОРИЯ СДЕЛКИ</div>{deal.timeline?.length ? deal.timeline.map(activity => <div className="history-row" key={activity.id}><span>{date(activity.createdAt)}</span><strong>{activity.action} · {activity.subject}</strong><small>{activity.userName}</small></div>) : <EmptyInline text="История появится после первого действия" />}</div></div>}</article>)}</div> : <div className="empty-state"><div className="empty-icon"><FileText size={21} /></div><strong>На этом этапе сделок нет</strong><span>Создайте новую сделку или измените фильтр этапа.</span><Button testId="button-empty-create-deal" onClick={() => setCreateOpen(true)}>Создать сделку <ArrowRight size={14} /></Button></div>}</QueryState>
    {createOpen && <Modal title="Новая сделка" eyebrow="ВХОДЯЩИЙ КЛИЕНТ" close={() => setCreateOpen(false)}><form className="form-stack" onSubmit={e => { e.preventDefault(); const form = new FormData(e.currentTarget); create.mutate({ data: { clientName: String(form.get('clientName')), propertyId: Number(form.get('propertyId')), amount: Number(form.get('amount')), commissionPercent: Number(form.get('commission')), stage: 'lead' } }, { onSuccess: () => { setCreateOpen(false); refreshDeals(); } }); }}><Field label="Клиент"><input name="clientName" required minLength={2} data-testid="input-deal-client" /></Field><Field label="Объект"><select name="propertyId" required data-testid="select-deal-property">{(properties || []).map(p => <option key={p.id} value={p.id}>{p.code} · {p.projectName} · {money(p.price)}</option>)}</select></Field><div className="form-two"><Field label="Сумма сделки, ₽"><input name="amount" type="number" min="1" required data-testid="input-deal-amount" /></Field><Field label="Комиссия, %"><input name="commission" type="number" min="0" max="100" defaultValue="2" data-testid="input-deal-commission" /></Field></div><Button type="submit" testId="button-submit-deal" disabled={create.isPending}>{create.isPending ? 'Создаём…' : 'Создать сделку'} <ArrowRight size={15} /></Button></form></Modal>}
  </Workspace>;
}

function AnalyticsPage() {
  const { data: session } = useGetCrmSession();
  const [period, setPeriod] = useState<'month' | 'quarter' | 'year'>('month');
  const canViewAnalytics = session?.user?.role === 'admin' || session?.user?.role === 'manager';
  const { data, isLoading, isError, refetch } = useGetCrmAnalytics(
    { period },
    { query: { enabled: canViewAnalytics } },
  );
  const funnelMax = Math.max(...(data?.dealStages.map(stage => stage.deals) ?? [0]), 1);
  const periodLabel = period === 'month' ? 'МЕСЯЦ' : period === 'quarter' ? 'КВАРТАЛ' : 'ГОД';
  return <Workspace active="/analytics">
    <PageTitle eyebrow="УПРАВЛЕНЧЕСКИЙ ОБЗОР" title="Аналитика" description="Продажи, остаток и вклад партнёрской сети." actions={canViewAnalytics && <select className="period-select" value={period} onChange={e => setPeriod(e.target.value as typeof period)} data-testid="select-analytics-period"><option value="month">Текущий месяц</option><option value="quarter">Квартал</option><option value="year">Год</option></select>} />
    {session?.user?.role === 'realtor' ? <section className="panel analytics-access-note"><ShieldCheck size={18} /><div><strong>Раздел доступен руководителю и менеджеру</strong><span>Рейтинг агентств и финансовые показатели доступны только внутренней команде.</span></div></section> : <QueryState loading={isLoading} error={isError} retry={() => refetch()}>{data && <>
      <section className="analytics-kpis">
        <div className="analytics-kpi dark-kpi"><span>ВЫРУЧКА ЗА ПЕРИОД</span><strong>{compactMoney(data.revenue)}</strong><small><ArrowUpRight size={13} /> {number(data.closedDealsCount)} закрытых сделок</small></div>
        <div className="analytics-kpi"><span>АКТИВНЫЕ БРОНИ</span><strong>{number(data.activeBookingsCount)}<i> объектов</i></strong><small><CalendarClock size={13} /> {compactMoney(data.reservedValue)} в резерве</small></div>
        <div className="analytics-kpi"><span>СРЕДНЯЯ ЦЕНА</span><strong>{compactMoney(data.averagePricePerSqm)}<i> / м²</i></strong><small><Building2 size={13} /> Квартиры и дома в продаже</small></div>
        <div className="analytics-kpi"><span>ПАРТНЁРСКИЕ ПРОДАЖИ</span><strong>{data.partnerSalesShare}<i>%</i></strong><small><Users size={13} /> Доля от выручки за период</small></div>
        <div className="analytics-kpi commission-kpi"><span>КОМИССИИ К ВЫПЛАТЕ</span><strong>{compactMoney(data.pendingCommissions)}</strong><small><Wallet size={13} /> {number(data.pendingCommissionCount)} сделок ждут согласования</small></div>
        <div className="analytics-kpi"><span>СТОИМОСТЬ ОСТАТКА</span><strong>{compactMoney(data.remainingValue)}</strong><small><Layers3 size={13} /> Свободные и забронированные объекты</small></div>
      </section>
      <div className="analytics-grid">
        <section className="panel ranking-panel"><div className="panel-head"><div><div className="eyebrow">ПАРТНЁРСКАЯ СЕТЬ</div><h2>Рейтинг агентств и риелторов</h2></div><span className="subtle">По сумме комиссии</span></div>{data.partners.length ? <div className="table-shell analytics-table-wrap"><table className="data-table analytics-table"><thead><tr><th>№</th><th>АГЕНТСТВО</th><th>РИЕЛТОР</th><th>ФИКСАЦИИ</th><th>ЗАКРЫТО СДЕЛОК</th><th>КОМИССИЯ</th></tr></thead><tbody>{data.partners.map((partner, index) => <tr key={`${partner.agency}-${partner.realtorName}`} data-testid={`rank-partner-${index}`}><td><strong className="mono">{String(index + 1).padStart(2, '0')}</strong></td><td>{partner.agency}</td><td>{partner.realtorName}</td><td>{number(partner.fixations)}</td><td>{number(partner.closedDeals)}</td><td><strong>{money(partner.commission)}</strong></td></tr>)}</tbody></table></div> : <EmptyInline text="Рейтинг появится после первых партнёрских фиксаций и сделок" />}</section>
        <section className="panel analytic-conversion"><div className="eyebrow">ВОРОНКА ПРОДАЖ</div><h2>Переходы по этапам</h2><div className="funnel-stage-list">{data.dealStages.map((stage, index) => <div className="funnel-stage" key={stage.stage} data-testid={`analytics-stage-${stage.stage}`}><div className="funnel-stage-head"><strong>{stage.label}</strong><span>{number(stage.deals)} · {stage.conversionFromPrevious === null ? 'старт' : `${stage.conversionFromPrevious}%`}</span></div><div className="funnel-track"><i style={{ width: `${stage.deals / funnelMax * 100}%` }} /></div></div>)}</div><Link href="/deals" className="inline-link">Открыть сделки <ArrowRight size={14} /></Link></section>
      </div>
      <section className="panel project-analytics"><div className="panel-head"><div><div className="eyebrow">ПРОЕКТНЫЙ ПОРТФЕЛЬ</div><h2>Продажи и остатки</h2></div><span className="subtle">На текущий момент и за выбранный период</span></div>{data.projects.length ? <div className="table-shell analytics-table-wrap"><table className="data-table analytics-project-table"><thead><tr><th>ПРОЕКТ</th><th>ОБЪЕКТОВ</th><th>СВОБОДНО</th><th>В БРОНИ</th><th>ПРОДАНО</th><th>СТОИМОСТЬ ОСТАТКА</th><th>СДЕЛКИ ЗА ПЕРИОД</th></tr></thead><tbody>{data.projects.map(project => <tr key={project.name}><td><strong>{project.name}</strong></td><td>{number(project.totalProperties)}</td><td>{number(project.available)}</td><td>{number(project.reserved)}</td><td>{number(project.sold)}</td><td><strong>{compactMoney(project.remainingValue)}</strong></td><td>{number(project.closedDeals)} · {compactMoney(project.salesValue)}</td></tr>)}</tbody></table></div> : <EmptyInline text="Проекты появятся после добавления объектов" />}</section>
      <section className="analytics-footnote"><ShieldCheck size={16} /><span>Выручка учитывает сделки, закрытые в выбранном периоде. Доля партнёров рассчитана по сумме таких сделок.</span><span>ПЕРИОД: {periodLabel}</span></section>
    </>}</QueryState>}
  </Workspace>;
}

function Router() {
  const base = import.meta.env.BASE_URL.replace(/\/$/, '');
  return <WouterRouter base={base}><ErrorBoundary><Switch><Route path="/" component={PublicCatalog} /><Route path="/catalog" component={PublicCatalog} /><Route path="/login" component={LoginPage} /><Route path="/dashboard" component={DashboardPage} /><Route path="/inventory" component={InventoryPage} /><Route path="/bookings" component={BookingsPage} /><Route path="/clients" component={ClientsPage} /><Route path="/deals" component={DealsPage} /><Route path="/analytics" component={AnalyticsPage} /><Route component={NotFound} /></Switch></ErrorBoundary></WouterRouter>;
}

function App() {
  return <QueryClientProvider client={queryClient}><TooltipProvider><Router /><Toaster /></TooltipProvider></QueryClientProvider>;
}

export default App;
