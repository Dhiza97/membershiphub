import { useState } from 'react'
import { ArrowRight, CheckCircle2, Circle } from 'lucide-react'
import { readProgress, stepsByRole, writeProgress } from './onboardingProgress.js'

export function Onboarding({ user, onNavigate }) {
	const [progress, setProgress] = useState(() => readProgress(user))
	const steps = stepsByRole[user.application_role]
	if (!steps) return null

	function updateProgress(next) {
		setProgress(next)
		writeProgress(user, next)
	}

	if (progress.dismissed) return <button type="button" className="text-xs font-semibold text-hub-purple underline underline-offset-2" onClick={() => updateProgress({ ...progress, dismissed: false })}>Getting started</button>

	const completed = steps.filter((step) => progress.visited.includes(step.view)).length
	return <section aria-labelledby="getting-started-title" className="border border-hub-line bg-white px-4 py-4 sm:px-5">
		<div className="flex flex-wrap items-start justify-between gap-3">
			<div><h2 id="getting-started-title" className="text-base font-semibold">Getting started</h2><p className="mt-1 text-xs text-hub-muted">{completed} of {steps.length} areas visited</p></div>
			<button type="button" className="min-h-9 text-xs font-semibold text-hub-muted underline underline-offset-2 hover:text-hub-ink" onClick={() => updateProgress({ ...progress, dismissed: true })}>Dismiss</button>
		</div>
		<ol className="mt-3 divide-y divide-hub-line">
			{steps.map((step) => {
				const visited = progress.visited.includes(step.view)
				const Icon = visited ? CheckCircle2 : Circle
				return <li key={step.view}><button type="button" onClick={() => onNavigate(step.view)} className="flex min-h-11 w-full items-center gap-3 text-left text-sm hover:text-hub-purple"><Icon size={17} className={visited ? 'shrink-0 text-hub-purple' : 'shrink-0 text-hub-muted'} aria-hidden="true" /><span className="flex-1">{step.label}</span><span className="sr-only">{visited ? 'Visited' : 'Not visited'}</span><ArrowRight size={15} aria-hidden="true" /></button></li>
			})}
		</ol>
	</section>
}