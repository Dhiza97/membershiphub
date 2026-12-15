import { useCallback, useEffect, useState } from 'react'
import {
	Building2,
	Bell,
	Award,
	ClipboardList,
	ChartNoAxesCombined,
	GraduationCap,
	LayoutDashboard,
	LibraryBig,
	ShieldCheck,
	UsersRound,
} from 'lucide-react'
import { AppShell } from './components/AppShell.jsx'
import { Drawer } from './components/Drawer.jsx'
import { Onboarding } from './components/Onboarding.jsx'
import { recordOnboardingVisit } from './components/onboardingProgress.js'
import { LoadingScreen, LoginScreen, MissingCohort } from './components/AuthScreens.jsx'
import { AccountSecurity, BranchInfo, BranchManager, UserManager } from './pages/AdminScreens.jsx'
import { CohortBoard, CohortDetail, CohortWizard } from './pages/CohortScreens.jsx'
import { SessionManager } from './pages/SessionScreens.jsx'
import { AssessmentManager, StudentAssessments } from './pages/AssessmentScreens.jsx'
import { ResultsManager } from './pages/ResultsScreens.jsx'
import { PublicCertificateVerification, StudentCertificateScreen } from './pages/CertificateScreens.jsx'
import { DashboardScreen } from './pages/DashboardScreens.jsx'
import { NotificationScreen } from './pages/NotificationScreens.jsx'
import { ProgramManager } from './pages/ProgramScreens.jsx'
import { api } from './services/api.js'

const NAV_ITEMS = {
	SUPER_ADMIN: [
		{ id: 'dashboard', label: 'Dashboard', icon: LayoutDashboard },
		{ id: 'notifications', label: 'Notifications', icon: Bell },
		{ id: 'programs', label: 'Programs', icon: LibraryBig },
		{ id: 'cohorts', label: 'Cohorts', icon: GraduationCap },
		{ id: 'assessments', label: 'Assessments', icon: ClipboardList },
		{ id: 'results', label: 'Results', icon: ChartNoAxesCombined },
		{ id: 'users', label: 'People', icon: UsersRound },
		{ id: 'branches', label: 'Branches', icon: Building2 },
		{ id: 'security', label: 'Account security', icon: ShieldCheck },
	],
	BRANCH_ADMIN: [
		{ id: 'dashboard', label: 'Dashboard', icon: LayoutDashboard },
		{ id: 'notifications', label: 'Notifications', icon: Bell },
		{ id: 'programs', label: 'Programs', icon: LibraryBig },
		{ id: 'cohorts', label: 'Cohorts', icon: GraduationCap },
		{ id: 'assessments', label: 'Assessments', icon: ClipboardList },
		{ id: 'results', label: 'Results', icon: ChartNoAxesCombined },
		{ id: 'users', label: 'People', icon: UsersRound },
		{ id: 'branch-info', label: 'My branch', icon: Building2 },
	],
	INSTRUCTOR: [
		{ id: 'dashboard', label: 'Dashboard', icon: LayoutDashboard },
		{ id: 'notifications', label: 'Notifications', icon: Bell },
		{ id: 'cohorts', label: 'My cohorts', icon: GraduationCap },
		{ id: 'assessments', label: 'Assessments', icon: ClipboardList },
		{ id: 'results', label: 'Results', icon: ChartNoAxesCombined },
	],
	STUDENT: [
		{ id: 'dashboard', label: 'Dashboard', icon: LayoutDashboard },
		{ id: 'notifications', label: 'Notifications', icon: Bell },
		{ id: 'assessments', label: 'My assessments', icon: ClipboardList },
		{ id: 'certificates', label: 'Certificates', icon: Award },
	],
}

const PAGE_TITLES = {
	dashboard: 'Dashboard',
	notifications: 'Notifications',
	programs: 'Programs',
	cohorts: 'Cohort management',
	'cohort-detail': 'Cohort detail',
	'cohort-wizard': 'Cohort setup',
	sessions: 'Sessions and attendance',
	assessments: 'Assessments',
	results: 'Results and eligibility',
	users: 'People management',
	branches: 'Branch management',
	'branch-info': 'Branch information',
	security: 'Account security',
}

function consumeNotificationRequest() {
	const url = new URL(window.location.href)
	let pending = url.searchParams.has('notifications')
	try {
		pending ||= window.sessionStorage.getItem('membershiphub-open-notifications') === '1'
		window.sessionStorage.removeItem('membershiphub-open-notifications')
	} catch {
		pending ||= false
	}
	if (url.searchParams.has('notifications')) {
		url.searchParams.delete('notifications')
		window.history.replaceState(window.history.state, '', url)
	}
	return pending
}

export default function App() {
	const [snapshot, setSnapshot] = useState(null)
	const [view, setView] = useState('dashboard')
	const [selectedCohortId, setSelectedCohortId] = useState(null)
	const [assessmentSession, setAssessmentSession] = useState(null)
	const [busy, setBusy] = useState(false)
	const [notice, setNotice] = useState('')
	const [notifications, setNotifications] = useState([])
	const [notificationError, setNotificationError] = useState('')
	const [loadError, setLoadError] = useState('')
	const verificationReference = new URLSearchParams(window.location.search).get('verify')
	const refreshAssessment = useCallback(async () => {
		setSnapshot(await api.snapshot())
	}, [])

	useEffect(() => {
		let active = true
		api.snapshot()
			.then((data) => {
				if (active) {
					try {
						const saved = JSON.parse(window.sessionStorage.getItem('membershiphub-navigation') || 'null')
						const allowedViews = (NAV_ITEMS[data.currentUser?.application_role] ?? []).map((item) => item.id)
						const validCohort = data.cohorts.some((cohort) => cohort.id === saved?.cohortId)
						const canCreateCohort = ['SUPER_ADMIN', 'BRANCH_ADMIN'].includes(data.currentUser?.application_role)
						if (saved?.userId === data.currentUser?.id && (allowedViews.includes(saved.view) || (validCohort && ['cohort-detail', 'cohort-wizard', 'sessions'].includes(saved.view)) || (saved.view === 'cohort-wizard' && !saved.cohortId && canCreateCohort))) {
							setView(saved.view)
							setSelectedCohortId(validCohort ? saved.cohortId : null)
						}
						if (data.currentUser && consumeNotificationRequest()) setView('notifications')
					} catch {
						window.sessionStorage.removeItem('membershiphub-navigation')
					}
					setSnapshot(data)
				}
			})
			.catch((error) => {
				if (active) setLoadError(`Unable to connect to the server: ${error.message}`)
			})
		return () => { active = false }
	}, [])

	useEffect(() => {
		if (!snapshot?.currentUser?.id) return undefined
		let active = true
		async function refresh() {
			try {
				const data = await api.getNotifications()
				if (active) { setNotifications(data); setNotificationError('') }
			} catch (error) {
				if (active) setNotificationError(error.message)
			}
		}
		refresh()
		const interval = window.setInterval(refresh, 30000)
		window.addEventListener('focus', refresh)
		return () => { active = false; window.clearInterval(interval); window.removeEventListener('focus', refresh) }
	}, [snapshot?.currentUser?.id])

	useEffect(() => {
		if (!navigator.serviceWorker) return undefined
		function onServiceWorkerMessage(event) {
			if (event.data?.type === 'OPEN_NOTIFICATIONS') {
				if (snapshot?.currentUser?.id) {
					setSelectedCohortId(null)
					setView('notifications')
				} else {
					try { window.sessionStorage.setItem('membershiphub-open-notifications', '1') } catch { return }
				}
			}
		}
		navigator.serviceWorker.addEventListener('message', onServiceWorkerMessage)
		return () => navigator.serviceWorker.removeEventListener('message', onServiceWorkerMessage)
	}, [snapshot?.currentUser?.id])

	useEffect(() => {
		if (!snapshot?.currentUser) return
		try {
			window.sessionStorage.setItem('membershiphub-navigation', JSON.stringify({ userId: snapshot.currentUser.id, view, cohortId: selectedCohortId }))
		} catch {
			return
		}
	}, [snapshot?.currentUser, view, selectedCohortId])

	useEffect(() => {
		if (!notice) return undefined
		const timeout = window.setTimeout(() => setNotice(''), 3500)
		return () => window.clearTimeout(timeout)
	}, [notice])

	if (verificationReference !== null) {
		return <PublicCertificateVerification initialReference={verificationReference} />
	}

	async function mutate(action, successMessage) {
		setBusy(true)
		try {
			const next = await action()
			setSnapshot(next)
			setNotice(successMessage)
			return next
		} finally {
			setBusy(false)
		}
	}

	async function signIn(credentials) {
		setBusy(true)
		setLoadError('')
		try {
			const data = await api.signIn(credentials)
			setSnapshot(data)
			setView(consumeNotificationRequest() ? 'notifications' : 'dashboard')
		} catch (error) {
			setLoadError(error.message)
		} finally {
			setBusy(false)
		}
	}

	async function signOut() {
		setBusy(true)
		try {
			setSnapshot(await api.signOut())
			setNotifications([])
			setView('dashboard')
			setSelectedCohortId(null)
		} catch (error) {
			setNotice(`Could not sign out: ${error.message}`)
		} finally {
			setBusy(false)
		}
	}

	if (!snapshot) {
		return <LoadingScreen error={loadError} />
	}

	const currentUser = snapshot.currentUser
	if (!currentUser) {
		return <LoginScreen busy={busy} error={loadError} onSignIn={signIn} />
	}

	const isSuperAdmin = currentUser.application_role === 'SUPER_ADMIN'
	const currentBranch = snapshot.branches.find((branch) => branch.id === currentUser.branch)
	const visibleBranches = isSuperAdmin ? snapshot.branches : snapshot.branches.filter((branch) => branch.id === currentUser.branch)
	const visibleCohorts = isSuperAdmin
		? snapshot.cohorts
		: currentUser.application_role === 'INSTRUCTOR'
			? snapshot.cohorts.filter((cohort) => cohort.instructor === currentUser.id)
			: snapshot.cohorts.filter((cohort) => cohort.branch === currentUser.branch)
	const selectedCohort = snapshot.cohorts.find((cohort) => cohort.id === selectedCohortId)

	async function saveCohort(input, close) {
		const data = await mutate(() => api.saveCohort(input, currentUser), input.status === 'READY' ? 'Cohort marked Ready.' : 'Draft saved.')
		const saved = input.id
			? data.cohorts.find((cohort) => cohort.id === input.id)
			: data.cohorts.reduce((latest, cohort) => cohort.id > latest.id ? cohort : latest, data.cohorts[0])
		setSelectedCohortId(saved.id)
		close()
	}

	async function updateCohort(input) {
		await mutate(() => api.saveCohort(input, currentUser), 'Cohort updated.')
	}

	async function saveUser(input) {
		await mutate(() => api.saveUser(input, currentUser), input.id ? 'Account updated.' : 'Account registered.')
	}

	async function saveBranch(input) {
		await mutate(() => api.saveBranch(input), input.id ? 'Branch updated.' : 'Branch created.')
	}

	async function saveProgram(input) {
		await mutate(() => api.saveProgram(input), input.id ? 'Program updated.' : 'Program created.')
	}

	async function saveSessionAssignment(cohortId, sessionId, input) {
		await mutate(() => input.id ? api.updateSessionAssignment(cohortId, sessionId, input.id, input) : api.createSessionAssignment(cohortId, sessionId, input), 'Assignment saved.')
	}

	async function markNotificationRead(id) {
		const updated = await api.markNotificationRead(id)
		setNotifications((current) => current.map((item) => item.id === id ? updated : item))
	}

	async function saveSession(input) {
		const data = await mutate(
			() => api.saveSession(input, currentUser),
			input.id ? 'Session updated.' : 'Session scheduled.',
		)
		return data.sessions.find((session) => session.id === input.id)
			?? data.sessions.filter((session) => session.cohort === input.cohort).reduce((latest, session) => !latest || session.id > latest.id ? session : latest, null)
	}

	async function recordAttendance(sessionId, studentId, input) {
		await mutate(
			() => api.setAttendance(sessionId, studentId, input, currentUser),
			'Attendance saved.',
		)
	}

	async function assessmentAction(method, ...args) {
		return mutate(() => api[method](...args, currentUser), '')
	}

	async function saveGraduationRequirements(cohortId, input) {
		return mutate(() => api.saveGraduationRequirements(cohortId, input, currentUser), 'Graduation requirements saved.')
	}

	async function finalizeGraduationResults(cohortId) {
		return mutate(() => api.finalizeGraduationResults(cohortId, currentUser), 'Results finalized.')
	}

	async function uploadCertificate(cohortId, studentId, file) {
		return mutate(() => api.uploadCertificate(cohortId, studentId, file), 'Certificate uploaded.')
	}

	async function changePassword(input) {
		setBusy(true)
		try {
			await api.changePassword(input)
		} finally {
			setBusy(false)
		}
	}

	function openCohortSessions(cohortId) {
		setSelectedCohortId(cohortId)
		setView('sessions')
	}

	function navigate(nextView) {
		recordOnboardingVisit(currentUser, nextView)
		setAssessmentSession(null)
		setView(nextView)
		setSelectedCohortId(null)
	}

	const visibleNav = NAV_ITEMS[currentUser.application_role] ?? NAV_ITEMS.BRANCH_ADMIN
	const pageTitle = PAGE_TITLES[view] ?? 'Training Hub'

	return (
		<AppShell
			navItems={visibleNav}
			view={view}
			currentUser={currentUser}
			currentBranch={currentBranch}
			isSuperAdmin={isSuperAdmin}
			pageTitle={pageTitle}
			unreadCount={notifications.filter((notification) => !notification.read_at).length}
			busy={busy}
			notice={notice}
			onNavigate={navigate}
			onSignOut={signOut}
		>
			{view === 'dashboard' && <DashboardScreen snapshot={snapshot} user={currentUser} onNavigate={navigate} onboarding={<Onboarding key={`${currentUser.id}-${currentUser.application_role}`} user={currentUser} onNavigate={navigate} />} onOpenCohort={(id) => { setSelectedCohortId(id); setView('cohort-detail') }} onOpenSessions={openCohortSessions} />}
			{view === 'notifications' && <NotificationScreen notifications={notifications} loadError={notificationError} onMarkRead={markNotificationRead} />}
			{view === 'programs' && (isSuperAdmin || currentUser.application_role === 'BRANCH_ADMIN') && <ProgramManager programs={snapshot.programs} branches={visibleBranches} currentUser={currentUser} busy={busy} onSave={saveProgram} />}
			{(view === 'cohorts' || (view === 'cohort-wizard' && !selectedCohort)) && <CohortBoard cohorts={visibleCohorts} branches={visibleBranches} users={snapshot.users} isSuperAdmin={isSuperAdmin} canCreate={isSuperAdmin || currentUser.application_role === 'BRANCH_ADMIN'} onCreate={() => { setSelectedCohortId(null); setView('cohort-wizard') }} onOpen={(id) => { setSelectedCohortId(id); setView('cohort-detail') }} />}
			{(view === 'cohort-detail' || view === 'cohort-wizard') && selectedCohort && <CohortDetail cohort={selectedCohort} branches={visibleBranches} users={snapshot.users} user={currentUser} busy={busy} onBack={() => setView('cohorts')} onEdit={() => setView('cohort-wizard')} onSessions={() => setView('sessions')} onSave={updateCohort} onSendNotification={(input) => api.sendCohortNotification(selectedCohort.id, input)} onAddStudent={(cohortId, studentId) => mutate(() => api.addStudent(cohortId, studentId, currentUser), 'Student enrolled.')} onRemoveStudent={(cohortId, studentId) => mutate(() => api.removeStudent(cohortId, studentId, currentUser), 'Student removed.')} />}
			{view === 'cohort-wizard' && <Drawer title={selectedCohort ? 'Edit cohort' : 'Create cohort'} wide busy={busy} onClose={() => setView(selectedCohort ? 'cohort-detail' : 'cohorts')}>{(close) => <div className="p-4 sm:p-6"><CohortWizard cohort={selectedCohort} programs={snapshot.programs} branches={visibleBranches} users={snapshot.users} user={currentUser} busy={busy} onCancel={close} onSave={(input) => saveCohort(input, close)} /></div>}</Drawer>}
			{view === 'sessions' && selectedCohort && <SessionManager cohort={selectedCohort} sessions={snapshot.sessions.filter((session) => session.cohort === selectedCohort.id)} assessments={snapshot.assessments} users={snapshot.users} branches={visibleBranches} attendance={snapshot.attendance} attendanceReport={snapshot.attendanceReports.find((report) => report.cohort.id === selectedCohort.id)} currentUser={currentUser} busy={busy} onBack={() => setView('cohort-detail')} onSaveSession={saveSession} onRecordAttendance={recordAttendance} onSaveAssignment={saveSessionAssignment} onCreateAssessment={(sessionId) => { setAssessmentSession({ cohort: selectedCohort.id, session: sessionId }); setView('assessments') }} />}
			{view === 'assessments' && (currentUser.application_role === 'STUDENT' ? <StudentAssessments snapshot={snapshot} user={currentUser} busy={busy} onAction={assessmentAction} onRefresh={refreshAssessment} /> : <AssessmentManager snapshot={snapshot} user={currentUser} busy={busy} onAction={assessmentAction} initialAssessment={assessmentSession} />)}
			{view === 'results' && currentUser.application_role !== 'STUDENT' && <ResultsManager snapshot={snapshot} user={currentUser} cohorts={visibleCohorts} busy={busy} onSaveRequirements={saveGraduationRequirements} onFinalize={finalizeGraduationResults} onUploadCertificate={uploadCertificate} />}
			{view === 'certificates' && currentUser.application_role === 'STUDENT' && <StudentCertificateScreen certificates={snapshot.certificates} />}
			{view === 'users' && <UserManager users={snapshot.users} branches={visibleBranches} currentUser={currentUser} busy={busy} onSave={saveUser} />}
			{view === 'branches' && isSuperAdmin && <BranchManager branches={snapshot.branches} users={snapshot.users} cohorts={snapshot.cohorts} busy={busy} onSave={saveBranch} />}
			{view === 'security' && isSuperAdmin && <AccountSecurity busy={busy} onChangePassword={changePassword} />}
			{view === 'branch-info' && !isSuperAdmin && <BranchInfo branch={currentBranch} users={snapshot.users} cohorts={visibleCohorts} />}
			{view === 'cohort-detail' && !selectedCohort && <MissingCohort onBack={() => setView('cohorts')} />}
		</AppShell>
	)
}
