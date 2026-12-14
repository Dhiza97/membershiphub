export const stepsByRole = {
	BRANCH_ADMIN: [
		{ view: 'branch-info', label: 'Review your branch' },
		{ view: 'users', label: 'Explore people management' },
		{ view: 'cohorts', label: 'Set up a cohort' },
	],
	INSTRUCTOR: [
		{ view: 'cohorts', label: 'Explore your cohorts' },
		{ view: 'assessments', label: 'Explore assessments' },
		{ view: 'results', label: 'Review results' },
	],
	STUDENT: [
		{ view: 'notifications', label: 'Check your notifications' },
		{ view: 'assessments', label: 'Explore your assessments' },
		{ view: 'certificates', label: 'Find your certificates' },
	],
}

function storageKey(user) {
	return `membershiphub-onboarding-v1-${user.id}-${user.application_role}`
}

export function readProgress(user) {
	try {
		const stored = JSON.parse(window.localStorage.getItem(storageKey(user)) || '{}')
		return { visited: Array.isArray(stored.visited) ? stored.visited : [], dismissed: stored.dismissed === true }
	} catch {
		return { visited: [], dismissed: false }
	}
}

export function writeProgress(user, progress) {
	try { window.localStorage.setItem(storageKey(user), JSON.stringify(progress)) } catch { return }
}

export function recordOnboardingVisit(user, view) {
	if (!stepsByRole[user.application_role]?.some((step) => step.view === view)) return
	const progress = readProgress(user)
	if (!progress.visited.includes(view)) writeProgress(user, { ...progress, visited: [...progress.visited, view] })
}