import { useState } from 'react'
import {
	Bell,
	ChevronsLeft,
	ChevronsRight,
	LogOut,
} from 'lucide-react'
import { displayName, roleName } from './userPresentation.js'

export function BrandMark() {
	return (
		<span className="grid size-8 shrink-0 place-items-center bg-hub-purple p-1">
			<img className="size-full object-contain" src="/TCCLogo.png" alt="TCC" />
		</span>
	)
}

function Avatar({ user, small = false }) {
	const initials = `${user.first_name?.[0] ?? ''}${user.last_name?.[0] ?? ''}` || (user.email || user.username).slice(0, 2)
	return <span className={`grid shrink-0 place-items-center bg-[#292729] font-bold text-white ${small ? 'size-7 text-[10px]' : 'size-9 text-xs'}`}>{initials}</span>
}

function NavButton({ item, active, onClick, compact = false, collapsed = false, unreadCount = 0 }) {
	const Icon = item.icon
	const collapsedLabel = item.id === 'notifications' && unreadCount > 0 ? `${item.label}, ${unreadCount} unread` : item.label
	return (
		<button type="button" onClick={onClick} aria-current={active ? 'page' : undefined} aria-label={collapsed ? collapsedLabel : undefined} title={collapsed ? collapsedLabel : undefined} className={`flex min-h-11 shrink-0 items-center text-left text-sm transition-colors ${compact ? 'min-h-10 gap-3 px-3 text-xs' : 'w-full px-5'} ${compact ? (active ? 'bg-hub-ink text-white' : 'text-hub-muted hover:bg-[#f1eff1] hover:text-hub-ink') : (active ? 'border-l-2 border-hub-yellow bg-[#211f21] font-semibold text-white' : 'border-l-2 border-transparent text-[#c5c2c5] hover:bg-[#1c1b1c] hover:text-white')}`}>
			<Icon size={16} className={active && !compact ? 'shrink-0 text-hub-yellow' : 'shrink-0'} aria-hidden="true" /><span className={compact ? '' : 'sidebar-label'}>{item.label}</span>
			{item.id === 'notifications' && unreadCount > 0 && <span className={`${compact ? '' : 'sidebar-badge'} ml-auto min-w-5 px-1 text-center text-xs font-semibold ${compact ? 'bg-hub-purple text-white' : 'bg-hub-yellow text-hub-ink'}`}><span className="sr-only">Unread: </span>{unreadCount > 99 ? '99+' : unreadCount}</span>}
		</button>
	)
}

export function AppShell({
	children,
	navItems,
	view,
	currentUser,
	currentBranch,
	isSuperAdmin,
	pageTitle,
	unreadCount,
	busy,
	notice,
	onNavigate,
	onSignOut,
}) {
	const [collapsed, setCollapsed] = useState(false)
	const workspace = isSuperAdmin ? 'Organization' : currentBranch?.name ?? 'Branch unassigned'
	const isActive = (item) => view === item.id || (view.startsWith('cohort-') && item.id === 'cohorts')
	const navGroups = [
		{ label: 'Workspace', ids: ['dashboard', 'programs', 'cohorts'] },
		{ label: 'Learning', ids: ['assessments', 'results', 'certificates'] },
		{ label: 'Administration', ids: ['users', 'branches', 'branch-info', 'security'] },
		{ label: 'Updates', ids: ['notifications'] },
	]
	const notificationsAvailable = navItems.some((item) => item.id === 'notifications')

	return (
		<div className="min-h-screen bg-[#f4f3f2] text-hub-ink">
			<div className={`app-shell-grid lg:grid lg:min-h-screen ${collapsed ? 'lg:grid-cols-[68px_minmax(0,1fr)]' : 'lg:grid-cols-[236px_minmax(0,1fr)]'}`}>
				<aside data-collapsed={collapsed} className="hidden min-w-0 overflow-x-hidden border-r border-[#242124] bg-[#0c0b0c] text-white lg:sticky lg:top-0 lg:flex lg:h-screen lg:flex-col lg:self-start lg:overflow-y-auto">
					<div className="flex min-h-17 items-center border-b border-[#262426] px-4">
						<BrandMark />
						<div className="sidebar-label min-w-0" aria-hidden={collapsed}><span className="block truncate text-sm font-semibold">Training Hub</span><span className="mt-0.5 block text-[10px] uppercase text-[#b8b4b8]">Church training</span></div>
					</div>
					<nav aria-label="Main navigation" className="flex-1 py-3">
						{navGroups.map((group) => {
							const items = navItems.filter((item) => group.ids.includes(item.id))
							if (!items.length) return null
							return <div key={group.label} className="py-2"><p aria-hidden={collapsed} className="sidebar-section-label px-5 text-[10px] font-semibold uppercase text-[#aaa6aa]">{group.label}</p>{items.map((item) => <NavButton key={item.id} item={item} active={isActive(item)} onClick={() => onNavigate(item.id)} collapsed={collapsed} unreadCount={unreadCount} />)}</div>
						})}
					</nav>
					<div className="border-t border-[#262426] p-4">
						<div className="flex items-center">
							<Avatar user={currentUser} />
							<div className="sidebar-label min-w-0 flex-1" aria-hidden={collapsed}><p className="truncate text-sm font-semibold">{displayName(currentUser)}</p><p className="mt-0.5 truncate text-xs text-[#b8b4b8]">{roleName(currentUser.application_role)}</p></div>
						</div>
						<button type="button" onClick={onSignOut} disabled={busy} aria-label={collapsed ? 'Sign out' : undefined} title={collapsed ? 'Sign out' : undefined} className="mt-3 flex min-h-9 w-full items-center px-1 text-xs font-semibold text-[#c5c2c5] hover:text-white disabled:opacity-50"><LogOut size={15} className="shrink-0" aria-hidden="true" /><span className="sidebar-label">Sign out</span></button>
					</div>
					<button type="button" onClick={() => setCollapsed((current) => !current)} aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'} aria-expanded={!collapsed} title={collapsed ? 'Expand sidebar' : 'Collapse sidebar'} className="flex min-h-11 items-center border-t border-[#262426] px-5 text-xs text-[#c5c2c5] hover:bg-[#1c1b1c] hover:text-white">{collapsed ? <ChevronsRight size={15} className="shrink-0" aria-hidden="true" /> : <ChevronsLeft size={15} className="shrink-0" aria-hidden="true" />}<span className="sidebar-label">Collapse</span></button>
				</aside>

				<div className="min-w-0">
					<header className="sticky top-0 z-20 border-b border-hub-line bg-white">
						<div className="flex min-h-14 items-center justify-between gap-4 px-4 sm:px-6 lg:px-8">
							<div className="flex min-w-0 items-center gap-2 lg:hidden"><BrandMark /><span className="truncate text-xs font-bold">Training Hub</span></div>
							<div className="hidden min-w-0 lg:block"><span className="block truncate text-[10px] font-bold uppercase text-hub-purple">{workspace}</span><span className="block truncate text-sm font-semibold text-hub-ink">{pageTitle}</span></div>
							<div className="ml-auto flex items-center gap-2 sm:gap-4">
								{notificationsAvailable && <button type="button" onClick={() => onNavigate('notifications')} aria-label={unreadCount ? `Notifications, ${unreadCount} unread` : 'Notifications'} title="Notifications" className="relative grid size-10 place-items-center text-hub-muted hover:text-hub-ink"><Bell size={18} aria-hidden="true" />{unreadCount > 0 && <span className="absolute right-1 top-1 size-2 rounded-full bg-hub-purple" />}</button>}
								<button type="button" onClick={onSignOut} disabled={busy} className="flex min-h-9 items-center gap-2 border-l border-hub-line pl-3 text-xs font-semibold text-hub-muted hover:text-hub-ink disabled:opacity-50 lg:hidden"><Avatar user={currentUser} small /><span className="sr-only">Sign out</span></button>
							</div>
						</div>
						<nav aria-label="Mobile navigation" className="flex gap-1 overflow-x-auto border-t border-hub-line px-3 py-1.5 lg:hidden">
							{navItems.map((item) => <NavButton key={item.id} item={item} active={isActive(item)} onClick={() => onNavigate(item.id)} compact unreadCount={unreadCount} />)}
						</nav>
					</header>

					<main className={`mx-auto min-h-[calc(100vh-112px)] w-full px-4 py-7 sm:px-6 sm:py-9 lg:px-8 ${view === 'dashboard' ? 'max-w-300' : 'max-w-375'}`}>
						{children}
					</main>
				</div>
			</div>
			{notice && <div role="status" aria-live="polite" className="fixed bottom-4 right-4 z-50 max-w-[calc(100vw-2rem)] border border-hub-ink bg-hub-ink px-4 py-3 text-sm font-medium text-white shadow-lg">{notice}</div>}
		</div>
	)
}