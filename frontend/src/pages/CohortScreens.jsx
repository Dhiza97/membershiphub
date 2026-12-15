import { useDeferredValue, useState } from 'react'
import { Drawer } from '../components/Drawer.jsx'
import {
  ArrowLeft,
  ArrowRight,
  Check,
  CheckCircle2,
  ChevronDown,
  Circle,
  ClipboardList,
  Pencil,
  Plus,
  Search,
  Send,
  Trash2,
} from 'lucide-react'

const STATUS_LABELS = {
  DRAFT: 'Draft',
  READY: 'Ready',
  ACTIVE: 'Active',
  COMPLETED: 'Completed',
  ARCHIVED: 'Archived',
}

const STATUS_STYLES = {
  DRAFT: 'bg-stone-100 text-stone-700',
  READY: 'bg-hub-yellow text-hub-ink',
  ACTIVE: 'bg-hub-purple text-white',
  COMPLETED: 'bg-emerald-100 text-emerald-900',
  ARCHIVED: 'bg-neutral-200 text-neutral-700',
}

const FLOW_STEPS = [
  { title: 'Details', caption: 'Name, branch, dates' },
  { title: 'Instructor', caption: 'Assign a cohort instructor' },
  { title: 'Students', caption: 'Build the roster' },
  { title: 'Review', caption: 'Confirm readiness' },
]

function displayDate(value) {
  if (!value) return 'Not set'
  const [year, month, day] = String(value).slice(0, 10).split('-').map(Number)
  if (!year || !month || !day) return 'Not set'
  return new Intl.DateTimeFormat('en', { month: 'short', day: 'numeric', year: 'numeric' }).format(
    new Date(year, month - 1, day),
  )
}

function fullName(user) {
  return [user?.first_name, user?.last_name].filter(Boolean).join(' ') || user?.username || 'Unassigned'
}

function studentCount(count) {
  return `${count} student${count === 1 ? '' : 's'}`
}

function StatusFlag({ status }) {
  return (
    <span className={`inline-flex items-center gap-2 whitespace-nowrap px-2.5 py-1 text-xs font-semibold ${STATUS_STYLES[status]}`}>
      <span className={`status-lamp ${status === 'READY' ? 'status-lamp-live' : ''}`} aria-hidden="true" />
      {STATUS_LABELS[status]}
    </span>
  )
}

function ReadinessLine({ ready, children }) {
  const Icon = ready ? CheckCircle2 : Circle
  return (
    <li className={`flex items-center gap-2 text-sm ${ready ? 'text-emerald-800' : 'text-hub-muted'}`}>
      <Icon size={16} aria-hidden="true" />
      {children}
    </li>
  )
}

export function CohortBoard({ cohorts, branches, users, isSuperAdmin, canCreate = true, onCreate, onOpen }) {
  const [search, setSearch] = useState('')
  const [status, setStatus] = useState('')
  const [branchId, setBranchId] = useState('')
  const deferredSearch = useDeferredValue(search.trim().toLowerCase())
  const filtered = cohorts.filter((cohort) => {
    const branchName = cohort.is_shared ? (cohort.participating_branch_details ?? []).map((item) => item.name).join(' ') : branches.find((branch) => branch.id === cohort.branch)?.name ?? ''
    const instructorName = fullName(users.find((user) => user.id === cohort.instructor))
    const searchMatch = !deferredSearch || [cohort.name, cohort.description, branchName, instructorName]
      .join(' ')
      .toLowerCase()
      .includes(deferredSearch)
    return searchMatch && (!status || cohort.status === status) && (!branchId || cohort.branch === Number(branchId) || (cohort.is_shared && cohort.participating_branches?.includes(Number(branchId))))
  })
  const liveCount = cohorts.filter((cohort) => cohort.status === 'ACTIVE').length
  const readyCount = cohorts.filter((cohort) => cohort.status === 'READY').length

  return (
    <section className="space-y-5">
      <div className="flex flex-col justify-between gap-4 border-b border-hub-line pb-5 sm:flex-row sm:items-end">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-hub-ink">Cohorts</h1>
          <p className="mt-1 text-sm text-hub-muted">
            {cohorts.length} total <span className="mx-2 text-hub-line">/</span> {readyCount} ready <span className="mx-2 text-hub-line">/</span> {liveCount} active
          </p>
        </div>
        {canCreate && <button
          type="button"
          onClick={onCreate}
          className="inline-flex min-h-11 items-center justify-center gap-2 bg-hub-purple px-4 text-sm font-semibold text-white transition-colors hover:bg-hub-purple-dark"
        >
          <Plus size={17} aria-hidden="true" />
          New cohort
        </button>}
      </div>

      <div className="flex flex-col gap-3 md:flex-row md:items-center">
        <label className="relative min-w-0 flex-1">
          <Search className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-hub-muted" size={17} aria-hidden="true" />
          <span className="sr-only">Search cohorts</span>
          <input
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder="Search cohorts, branches, instructors"
            className="min-h-11 w-full border border-hub-line bg-white pl-10 pr-3 text-sm placeholder:text-hub-muted/80 focus:border-hub-purple focus:outline-none focus:ring-2 focus:ring-hub-purple/15"
          />
        </label>
        <label className="relative min-w-40">
          <span className="sr-only">Filter by status</span>
          <select value={status} onChange={(event) => setStatus(event.target.value)} className="min-h-11 w-full appearance-none border border-hub-line bg-white px-3 pr-9 text-sm focus:border-hub-purple focus:outline-none focus:ring-2 focus:ring-hub-purple/15">
            <option value="">All statuses</option>
            {Object.entries(STATUS_LABELS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
          <ChevronDown className="pointer-events-none absolute right-3 top-1/2 -translate-y-1/2 text-hub-muted" size={16} aria-hidden="true" />
        </label>
        {isSuperAdmin && (
          <label className="relative min-w-44">
            <span className="sr-only">Filter by branch</span>
            <select value={branchId} onChange={(event) => setBranchId(event.target.value)} className="min-h-11 w-full appearance-none border border-hub-line bg-white px-3 pr-9 text-sm focus:border-hub-purple focus:outline-none focus:ring-2 focus:ring-hub-purple/15">
              <option value="">All branches</option>
              {branches.map((branch) => <option key={branch.id} value={branch.id}>{branch.name}</option>)}
            </select>
            <ChevronDown className="pointer-events-none absolute right-3 top-1/2 -translate-y-1/2 text-hub-muted" size={16} aria-hidden="true" />
          </label>
        )}
      </div>

      <div className="hidden overflow-hidden border border-hub-line bg-white lg:block">
        <table className="w-full table-fixed border-collapse text-left">
          <thead className="bg-hub-ink text-xs uppercase text-white">
            <tr>
              <th className="w-[28%] px-4 py-3 font-semibold">Cohort</th>
              {isSuperAdmin && <th className="w-[17%] px-4 py-3 font-semibold">Branch</th>}
              <th className="w-[18%] px-4 py-3 font-semibold">Instructor</th>
              <th className="w-[12%] px-4 py-3 text-center font-semibold">Students</th>
              <th className="w-[17%] px-4 py-3 font-semibold">Dates</th>
              <th className="w-[16%] px-4 py-3 font-semibold">Status</th>
            </tr>
          </thead>
          <tbody>
            {filtered.map((cohort, index) => {
              const branch = branches.find((item) => item.id === cohort.branch)
              const instructor = users.find((item) => item.id === cohort.instructor)
              return (
                <tr key={cohort.id} className={`board-row border-t border-hub-line transition-colors hover:bg-[#fbf8fc] ${index % 2 ? 'bg-[#fcfbfc]' : 'bg-white'}`}>
                  <td className="px-4 py-3.5">
                    <button type="button" onClick={() => onOpen(cohort.id)} className="block max-w-full text-left font-semibold text-hub-ink underline-offset-4 hover:text-hub-purple hover:underline">
                      <span className="block truncate">{cohort.name || 'Untitled draft'}</span>
                    </button>
                    <span className="mt-1 block truncate text-xs text-hub-muted">{cohort.description || 'Details not added'}</span>
                  </td>
                  {isSuperAdmin && <td className="truncate px-4 py-3.5 text-sm text-hub-muted">{cohort.is_shared ? 'Multiple branches' : branch?.name ?? 'Unknown branch'}</td>}
                  <td className="truncate px-4 py-3.5 text-sm">{fullName(instructor)}</td>
                  <td className="px-4 py-3.5 text-center font-medium tabular-nums">{cohort.students.length}</td>
                  <td className="px-4 py-3.5 text-xs leading-5 text-hub-muted">
                    <span className="block">{displayDate(cohort.start_date)}</span>
                    <span className="block">to {displayDate(cohort.end_date)}</span>
                  </td>
                  <td className="px-4 py-3.5"><StatusFlag status={cohort.status} /></td>
                </tr>
              )
            })}
          </tbody>
        </table>
        {filtered.length === 0 && <EmptyCohorts hasCohorts={cohorts.length > 0} canCreate={canCreate} onCreate={onCreate} />}
      </div>

      <div className="divide-y divide-hub-line border-y border-hub-line bg-white lg:hidden">
        {filtered.map((cohort) => {
          const branch = branches.find((item) => item.id === cohort.branch)
          const instructor = users.find((item) => item.id === cohort.instructor)
          return (
            <button type="button" key={cohort.id} onClick={() => onOpen(cohort.id)} className="grid w-full gap-3 px-4 py-4 text-left hover:bg-[#fbf8fc]">
              <span className="flex min-w-0 items-center justify-between gap-3">
                <span className="truncate font-semibold">{cohort.name || 'Untitled draft'}</span>
                <StatusFlag status={cohort.status} />
              </span>
              <span className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-hub-muted">
                {isSuperAdmin && <span>{cohort.is_shared ? 'Multiple branches' : branch?.name}</span>}
                <span>{fullName(instructor)}</span>
                <span>{studentCount(cohort.students.length)}</span>
              </span>
              <span className="text-xs tabular-nums text-hub-muted">{displayDate(cohort.start_date)} – {displayDate(cohort.end_date)}</span>
            </button>
          )
        })}
        {filtered.length === 0 && <EmptyCohorts hasCohorts={cohorts.length > 0} canCreate={canCreate} onCreate={onCreate} />}
      </div>
    </section>
  )
}

function EmptyCohorts({ hasCohorts, canCreate, onCreate }) {
  return (
    <div className="px-5 py-12 text-center">
      <ClipboardList className="mx-auto text-hub-purple" size={28} aria-hidden="true" />
      <h2 className="mt-3 font-semibold">{hasCohorts ? 'No matching cohorts' : 'No cohorts yet'}</h2>
      <p className="mt-1 text-sm text-hub-muted">{hasCohorts ? 'Change a filter or search term.' : 'Start a draft and add the details when you are ready.'}</p>
      {!hasCohorts && canCreate && <button type="button" onClick={onCreate} className="mt-4 text-sm font-semibold text-hub-purple underline underline-offset-4">Create a cohort</button>}
    </div>
  )
}

export function CohortWizard({ cohort, programs = [], branches, users, user, busy, onCancel, onSave }) {
  const initialBranch = cohort?.branch ?? user.branch ?? branches.find((branch) => branch.is_active)?.id ?? ''
  const [draft, setDraft] = useState(() => cohort ? { ...structuredClone(cohort), branch: cohort.is_shared ? null : cohort.branch } : {
    branch: initialBranch,
    program: programs.find((program) => program.branch === null && program.is_active && program.name.toLowerCase() === 'membership training')?.id ?? '',
    is_shared: false,
    participating_branches: [],
    timezone: '',
    name: '',
    description: '',
    start_date: '',
    end_date: '',
    status: 'DRAFT',
    instructor: null,
    students: [],
  })
  const [step, setStep] = useState(0)
  const [studentSearch, setStudentSearch] = useState('')
  const [instructorSearch, setInstructorSearch] = useState('')
  const [formError, setFormError] = useState('')
  const [fieldError, setFieldError] = useState('')
  const currentBranch = Number(draft.branch)
  const branch = branches.find((item) => item.id === currentBranch)
  const availablePrograms = programs.filter((program) => (program.branch === null || (!draft.is_shared && program.branch === currentBranch)) && (program.is_active || program.id === cohort?.program))
  const selectedProgram = programs.find((program) => program.id === Number(draft.program))
  const canChooseScope = user.application_role === 'SUPER_ADMIN' && !cohort
  const selectedBranches = draft.is_shared ? draft.participating_branches ?? [] : [currentBranch]
  const instructors = users.filter((item) => selectedBranches.includes(item.branch) && item.application_role === 'INSTRUCTOR' && item.is_active)
  const students = users.filter((item) => selectedBranches.includes(item.branch) && item.application_role === 'STUDENT' && item.is_active)
  const selectedInstructor = users.find((item) => item.id === Number(draft.instructor))
  const selectedStudents = students.filter((item) => draft.students.includes(item.id))
  const filteredStudents = students.filter((item) => `${fullName(item)} ${item.username}`.toLowerCase().includes(studentSearch.toLowerCase()))
  const filteredInstructors = instructors.filter((item) => `${fullName(item)} ${item.username}`.toLowerCase().includes(instructorSearch.toLowerCase()))
  const dateOrderValid = !draft.start_date || !draft.end_date || draft.end_date >= draft.start_date
  const checks = [
    { label: 'Cohort name', ready: Boolean(draft.name.trim()) },
    { label: 'Description', ready: Boolean(draft.description.trim()) },
    { label: 'Start and end dates', ready: Boolean(draft.start_date && draft.end_date && dateOrderValid) },
    { label: 'One assigned instructor', ready: Boolean(selectedInstructor) },
    { label: 'At least one student', ready: selectedStudents.length > 0 },
    ...(draft.is_shared ? [
      { label: 'Organization-wide program', ready: Boolean(selectedProgram && selectedProgram.branch === null) },
      { label: 'At least two participating branches', ready: selectedBranches.length >= 2 },
      { label: 'Cohort timezone', ready: Boolean(draft.timezone?.trim()) },
    ] : []),
  ]
  const canConfirm = checks.every((check) => check.ready)

  function update(field, value) {
    setDraft((current) => ({ ...current, [field]: value }))
    setFormError('')
    setFieldError('')
  }

  function toggleStudent(studentId) {
    const next = draft.students.includes(studentId)
      ? draft.students.filter((id) => id !== studentId)
      : [...draft.students, studentId]
    update('students', next)
  }

  async function save(status) {
    setFormError('')
    setFieldError('')
    try {
    await onSave({ ...draft, status: status ?? draft.status })
    } catch (error) {
      setFormError(error.message)
      setFieldError(error.field ?? '')
    }
  }

  return (
    <section className="space-y-5">
      <div className="flex items-start justify-between gap-4 border-b border-hub-line pb-4">
        <p className="text-sm text-hub-muted">{draft.name || 'Untitled draft'} · {draft.is_shared ? 'Organization-wide' : branch?.name ?? 'Choose a branch'}</p>
        <span className={`hidden px-2.5 py-1 text-xs font-semibold sm:inline-flex ${STATUS_STYLES[draft.status]}`}>{STATUS_LABELS[draft.status]}</span>
      </div>

      {formError && <p role="alert" className="border border-red-300 bg-red-50 px-3 py-2 text-sm text-red-900">{formError}</p>}

      <div className="grid gap-6">
        <nav aria-label="Cohort setup steps" className="grid grid-cols-2 gap-1 border-b border-hub-line pb-4">
          {FLOW_STEPS.map((item, index) => {
            const complete = index < step
            return (
              <button type="button" key={item.title} onClick={() => setStep(index)} aria-current={index === step ? 'step' : undefined} className={`flex min-h-14 items-start gap-3 px-2 py-2.5 text-left xl:w-full ${index === step ? 'bg-[#f5eff5] text-hub-purple' : 'text-hub-muted hover:bg-white hover:text-hub-ink'}`}>
                <span className={`mt-0.5 grid size-6 shrink-0 place-items-center border text-xs font-semibold ${index === step ? 'border-hub-purple bg-hub-purple text-white' : complete ? 'border-emerald-700 bg-emerald-700 text-white' : 'border-hub-line bg-white'}`}>
                  {complete ? <Check size={14} aria-hidden="true" /> : index + 1}
                </span>
                <span className="min-w-0">
                  <span className="block text-sm font-semibold">{item.title}</span>
                  <span className="hidden truncate text-xs text-hub-muted sm:block">{item.caption}</span>
                </span>
              </button>
            )
          })}
        </nav>

        <div className="min-w-0">
          {step === 0 && (
            <div className="max-w-3xl space-y-5">
              <h2 className="text-lg font-semibold">Cohort details</h2>
              {canChooseScope && <fieldset className="space-y-3"><legend className="text-sm font-medium">Cohort scope</legend><div className="flex flex-wrap gap-5"><label className="flex min-h-10 items-center gap-2 text-sm"><input type="radio" name="cohort-scope" checked={!draft.is_shared} onChange={() => setDraft((current) => ({ ...current, is_shared: false, branch: branches.find((item) => item.is_active)?.id ?? '', participating_branches: [], timezone: '', instructor: null, students: [] }))} />Single branch</label><label className="flex min-h-10 items-center gap-2 text-sm"><input type="radio" name="cohort-scope" checked={draft.is_shared} onChange={() => setDraft((current) => ({ ...current, is_shared: true, branch: null, program: programs.find((program) => program.id === Number(current.program))?.branch === null ? current.program : '', participating_branches: [], timezone: '', instructor: null, students: [] }))} />Multiple branches</label></div></fieldset>}
              {!draft.is_shared && (user.application_role === 'SUPER_ADMIN' && !cohort ? (
                <label className="block text-sm font-medium">Branch
                  <select value={draft.branch} onChange={(event) => {
                    const nextBranch = Number(event.target.value)
                    setDraft((current) => ({ ...current, branch: nextBranch, program: programs.find((program) => program.id === Number(current.program))?.branch == null ? current.program : '', instructor: null, students: [] }))
                    setFormError('')
                    setFieldError('')
                  }} className="mt-1.5 min-h-11 w-full border border-hub-line bg-white px-3 text-sm focus:border-hub-purple focus:outline-none focus:ring-2 focus:ring-hub-purple/15">
                    {branches.filter((item) => item.is_active).map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
                  </select>
                </label>
              ) : (
                <div className="border-b border-hub-line pb-3">
                  <span className="block text-xs font-semibold uppercase text-hub-muted">Assigned branch</span>
                  <span className="mt-1 block text-sm font-medium">{branch?.name ?? 'Branch unavailable'}</span>
                </div>
              ))}
              <label className="block text-sm font-medium">Program
                <select value={draft.program ?? ''} disabled={Boolean(cohort && (cohort.status !== 'DRAFT' || cohort.is_shared))} onChange={(event) => {
                  const programId = event.target.value ? Number(event.target.value) : ''
                  const nextProgram = programs.find((program) => program.id === programId)
                  setDraft((current) => ({ ...current, program: programId, is_shared: nextProgram?.branch === null || !programId ? current.is_shared : false, participating_branches: nextProgram?.branch === null || !programId ? current.participating_branches : [], students: nextProgram?.branch === null || !programId ? current.students : current.students.filter((id) => users.find((person) => person.id === id)?.branch === currentBranch) }))
                  setFormError('')
                }} className="mt-1.5 min-h-11 w-full border border-hub-line bg-white px-3 text-sm focus:border-hub-purple focus:outline-none focus:ring-2 focus:ring-hub-purple/15 disabled:bg-[#f4f2f4] disabled:text-hub-muted">
                  <option value="">No program selected</option>
                  {availablePrograms.map((program) => <option key={program.id} value={program.id}>{program.name}{program.branch === null ? ' (Organization-wide)' : ''}{!program.is_active ? ' (Inactive)' : ''}</option>)}
                </select>
              </label>
              {draft.is_shared && <>
                <fieldset className="space-y-2"><legend className="text-sm font-medium">Participating branches</legend><div className="divide-y divide-hub-line border-y border-hub-line bg-white">{branches.filter((item) => item.is_active || selectedBranches.includes(item.id)).map((item) => <label key={item.id} className="flex min-h-11 items-center gap-3 px-3 text-sm"><input type="checkbox" checked={selectedBranches.includes(item.id)} disabled={Boolean(cohort)} onChange={(event) => setDraft((current) => ({ ...current, participating_branches: event.target.checked ? [...current.participating_branches, item.id] : current.participating_branches.filter((id) => id !== item.id), instructor: !event.target.checked && users.find((person) => person.id === current.instructor)?.branch === item.id ? null : current.instructor, students: event.target.checked ? current.students : current.students.filter((id) => users.find((person) => person.id === id)?.branch !== item.id) }))} /><span>{item.name}</span></label>)}</div></fieldset>
                <label className="block text-sm font-medium">Cohort timezone<input value={draft.timezone ?? ''} disabled={Boolean(cohort)} onChange={(event) => update('timezone', event.target.value)} required placeholder="e.g. Africa/Accra" className="mt-1.5 min-h-11 w-full border border-hub-line bg-white px-3 text-sm focus:border-hub-purple focus:outline-none disabled:bg-[#f4f2f4]" /></label>
                <p className="text-xs text-hub-muted">Participating branches and timezone are fixed after the cohort is created.</p>
                {selectedBranches.length < 2 && <p role="status" className="text-sm text-hub-muted">Select at least two branches to save this cohort.</p>}
              </>}
              <label className="block text-sm font-medium">Cohort name
                <input value={draft.name} onChange={(event) => update('name', event.target.value)} aria-invalid={fieldError === 'name'} placeholder="e.g. Foundations · January 2027" className="mt-1.5 min-h-11 w-full border border-hub-line bg-white px-3 text-sm placeholder:text-hub-muted/80 focus:border-hub-purple focus:outline-none focus:ring-2 focus:ring-hub-purple/15" />
              </label>
              <label className="block text-sm font-medium">Description
                <textarea value={draft.description} onChange={(event) => update('description', event.target.value)} rows={3} placeholder="What will this cohort cover?" className="mt-1.5 w-full resize-y border border-hub-line bg-white px-3 py-2.5 text-sm placeholder:text-hub-muted/80 focus:border-hub-purple focus:outline-none focus:ring-2 focus:ring-hub-purple/15" />
              </label>
              <div className="grid gap-4 sm:grid-cols-2">
                <label className="block text-sm font-medium">Start date
                  <input type="date" value={draft.start_date ?? ''} onChange={(event) => update('start_date', event.target.value)} className="mt-1.5 min-h-11 w-full border border-hub-line bg-white px-3 text-sm focus:border-hub-purple focus:outline-none focus:ring-2 focus:ring-hub-purple/15" />
                </label>
                <label className="block text-sm font-medium">End date
                  <input type="date" value={draft.end_date ?? ''} onChange={(event) => update('end_date', event.target.value)} aria-invalid={!dateOrderValid} className="mt-1.5 min-h-11 w-full border border-hub-line bg-white px-3 text-sm focus:border-hub-purple focus:outline-none focus:ring-2 focus:ring-hub-purple/15" />
                </label>
              </div>
              {!dateOrderValid && <p role="alert" className="text-sm text-red-800">The end date must be on or after the start date.</p>}
            </div>
          )}

          {step === 1 && (
            <div className="max-w-3xl space-y-7">
              <div>
                <h2 className="text-lg font-semibold">Assign an instructor</h2>
                <p className="mt-1 text-sm text-hub-muted">Choose one active instructor from {draft.is_shared ? 'a participating branch' : branch?.name ?? 'this branch'}.</p>
              </div>
              <section className="space-y-3">
                <h3 className="text-xs font-bold uppercase text-hub-muted">Assigned instructor</h3>
                <label className="relative block">
                  <Search className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-hub-muted" size={16} aria-hidden="true" />
                  <span className="sr-only">Search instructors</span>
                  <input value={instructorSearch} onChange={(event) => setInstructorSearch(event.target.value)} placeholder="Search instructors" className="min-h-11 w-full border border-hub-line bg-white pl-10 pr-3 text-sm focus:border-hub-purple focus:outline-none focus:ring-2 focus:ring-hub-purple/15" />
                </label>
                <div className="divide-y divide-hub-line border-y border-hub-line bg-white">
                  {filteredInstructors.map((instructor) => (
                    <label key={instructor.id} className="flex min-h-16 cursor-pointer items-center gap-3 px-3 py-3 hover:bg-[#fbf8fc]">
                      <input type="radio" name="instructor" checked={Number(draft.instructor) === instructor.id} onChange={() => update('instructor', instructor.id)} className="size-4 accent-[#94007e]" />
                      <span className="grid size-9 shrink-0 place-items-center bg-[#efe5ef] text-xs font-bold text-hub-purple">{instructor.first_name[0]}{instructor.last_name[0]}</span>
                      <span className="min-w-0 flex-1"><span className="block truncate text-sm font-semibold">{fullName(instructor)}</span><span className="block truncate text-xs text-hub-muted">{instructor.email}{draft.is_shared ? ` · ${branches.find((item) => item.id === instructor.branch)?.name ?? 'Branch unavailable'}` : ''}</span></span>
                      {Number(draft.instructor) === instructor.id && <CheckCircle2 className="text-hub-purple" size={18} aria-label="Selected" />}
                    </label>
                  ))}
                  {filteredInstructors.length === 0 && <p className="px-4 py-8 text-center text-sm text-hub-muted">No active instructors found in the selected branches.</p>}
                </div>
                {draft.instructor && <button type="button" onClick={() => update('instructor', null)} className="text-sm font-semibold text-hub-purple underline underline-offset-4">Remove instructor assignment</button>}
              </section>
            </div>
          )}

          {step === 2 && (
            <div className="max-w-3xl space-y-4">
              <div className="flex items-end justify-between gap-4">
                <div>
                  <h2 className="text-lg font-semibold">Build the student roster</h2>
                  <p className="mt-1 text-sm text-hub-muted">Select existing students from {draft.is_shared ? 'the participating branches' : branch?.name ?? 'this branch'}.</p>
                </div>
                <span className="shrink-0 text-sm font-semibold tabular-nums">{selectedStudents.length} selected</span>
              </div>
              <label className="relative block">
                <Search className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-hub-muted" size={16} aria-hidden="true" />
                <span className="sr-only">Search students</span>
                <input value={studentSearch} onChange={(event) => setStudentSearch(event.target.value)} placeholder="Search students" className="min-h-11 w-full border border-hub-line bg-white pl-10 pr-3 text-sm focus:border-hub-purple focus:outline-none focus:ring-2 focus:ring-hub-purple/15" />
              </label>
              <div className="divide-y divide-hub-line border-y border-hub-line bg-white">
                {filteredStudents.map((student) => (
                  <label key={student.id} className="flex min-h-16 cursor-pointer items-center gap-3 px-3 py-3 hover:bg-[#fbf8fc]">
                    <input type="checkbox" checked={draft.students.includes(student.id)} onChange={() => toggleStudent(student.id)} className="size-4 accent-[#94007e]" />
                    <span className="grid size-9 shrink-0 place-items-center bg-[#f0edf0] text-xs font-bold text-hub-ink">{student.first_name[0]}{student.last_name[0]}</span>
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-sm font-semibold">{fullName(student)}</span>
                      <span className="block truncate text-xs text-hub-muted">{student.email}{draft.is_shared ? ` · ${branches.find((item) => item.id === student.branch)?.name ?? 'Branch unavailable'}` : ''}</span>
                    </span>
                    {draft.students.includes(student.id) && <CheckCircle2 className="text-hub-purple" size={18} aria-hidden="true" />}
                  </label>
                ))}
                {filteredStudents.length === 0 && <p className="px-4 py-8 text-center text-sm text-hub-muted">No existing students found. Add the account from People, then return to this cohort.</p>}
              </div>
            </div>
          )}

          {step === 3 && (
            <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_300px]">
              <div className="space-y-5">
                <div>
                  <h2 className="text-lg font-semibold">Review cohort</h2>
                  <p className="mt-1 text-sm text-hub-muted">Check the setup before confirming it as Ready.</p>
                </div>
                <dl className="divide-y divide-hub-line border-y border-hub-line bg-white">
                  <ReviewRow label="Cohort">{draft.name || 'Not added'}</ReviewRow>
                  <ReviewRow label="Program">{selectedProgram?.name ?? 'Not selected'}</ReviewRow>
                  {!draft.is_shared && <ReviewRow label="Branch">{branch?.name ?? 'Not assigned'}</ReviewRow>}
                  {draft.is_shared && <><ReviewRow label="Participating branches">{branches.filter((item) => selectedBranches.includes(item.id)).map((item) => item.name).join(', ')}</ReviewRow><ReviewRow label="Timezone">{draft.timezone}</ReviewRow></>}
                  <ReviewRow label="Dates">{displayDate(draft.start_date)} to {displayDate(draft.end_date)}</ReviewRow>
                  <ReviewRow label="Instructor">{selectedInstructor ? fullName(selectedInstructor) : 'Not assigned'}</ReviewRow>
                  <ReviewRow label="Students">{selectedStudents.length ? selectedStudents.map(fullName).join(', ') : 'None enrolled'}</ReviewRow>
                </dl>
                <div className="border-y border-hub-line py-4">
                  <h3 className="text-sm font-semibold">Description</h3>
                  <p className="mt-1 whitespace-pre-wrap text-sm leading-6 text-hub-muted">{draft.description || 'Not added'}</p>
                </div>
              </div>
              <aside className="h-fit border border-hub-line bg-white p-4">
                <h3 className="text-sm font-semibold">Readiness</h3>
                <ul className="mt-3 space-y-3">
                  {checks.map((check) => <ReadinessLine key={check.label} ready={check.ready}>{check.label}</ReadinessLine>)}
                </ul>
                {!canConfirm && <p className="mt-4 border-t border-hub-line pt-3 text-xs leading-5 text-hub-muted">Save as Draft to keep working later. All checks must pass before Ready.</p>}
              </aside>
            </div>
          )}
        </div>
      </div>

      <div className="sticky bottom-0 z-10 flex flex-wrap items-center justify-between gap-3 border-t border-hub-line bg-white py-3">
        <button type="button" onClick={onCancel} className="min-h-10 px-2 text-sm font-semibold text-hub-muted hover:text-hub-ink">Cancel</button>
        <div className="flex flex-wrap items-center gap-2">
          {step > 0 && <button type="button" onClick={() => setStep((current) => current - 1)} className="inline-flex min-h-10 items-center gap-2 border border-hub-line bg-white px-3 text-sm font-semibold hover:border-hub-purple"><ArrowLeft size={16} aria-hidden="true" />Back</button>}
          <button type="button" disabled={busy || (draft.is_shared && (selectedBranches.length < 2 || !selectedProgram || !draft.timezone?.trim()))} onClick={() => save(cohort ? draft.status : 'DRAFT')} className="min-h-10 border border-hub-line bg-white px-3 text-sm font-semibold hover:border-hub-purple disabled:opacity-50">{cohort ? 'Save changes' : 'Save draft'}</button>
          {step < 3 ? (
            <button type="button" onClick={() => setStep((current) => Math.min(3, current + 1))} className="inline-flex min-h-10 items-center gap-2 bg-hub-purple px-4 text-sm font-semibold text-white hover:bg-hub-purple-dark">Continue<ArrowRight size={16} aria-hidden="true" /></button>
          ) : (
            <button type="button" disabled={!canConfirm || busy} onClick={() => save('READY')} className="inline-flex min-h-10 items-center gap-2 bg-hub-purple px-4 text-sm font-semibold text-white hover:bg-hub-purple-dark disabled:cursor-not-allowed disabled:opacity-45"><Check size={16} aria-hidden="true" />Confirm Ready</button>
          )}
        </div>
      </div>
    </section>
  )
}

function ReviewRow({ label, children }) {
  return <div className="grid gap-1 px-4 py-3 sm:grid-cols-[130px_minmax(0,1fr)] sm:gap-4"><dt className="text-xs font-semibold uppercase text-hub-muted">{label}</dt><dd className="min-w-0 break-words text-sm font-medium">{children}</dd></div>
}

export function CohortDetail({ cohort, branches, users, user, onBack, onEdit, onSessions, onSave, onSendNotification, onAddStudent, onRemoveStudent, busy }) {
  const [nextStatus, setNextStatus] = useState(cohort.status)
  const [studentId, setStudentId] = useState('')
  const [error, setError] = useState('')
  const [messageResult, setMessageResult] = useState('')
  const [sendingMessage, setSendingMessage] = useState(false)
  const [composingMessage, setComposingMessage] = useState(false)
  const [messageError, setMessageError] = useState('')
  const branch = branches.find((item) => item.id === cohort.branch)
  const instructor = users.find((item) => item.id === cohort.instructor)
  const roster = cohort.students.map((id) => users.find((item) => item.id === id)).filter(Boolean)
  const allowedBranches = cohort.is_shared ? cohort.participating_branches : [cohort.branch]
  const availableStudents = users.filter((item) => item.application_role === 'STUDENT' && allowedBranches.includes(item.branch) && item.is_active && !cohort.students.includes(item.id))
  const canManage = user.application_role === 'SUPER_ADMIN' || user.application_role === 'BRANCH_ADMIN'
  const canSend = canManage || (user.application_role === 'INSTRUCTOR' && user.id === cohort.instructor)

  async function sendMessage(event, close) {
    event.preventDefault()
    const form = event.currentTarget
    const values = new FormData(form)
    setMessageError('')
    setMessageResult('')
    setSendingMessage(true)
    try {
      const result = await onSendNotification({ title: values.get('title'), message: values.get('message') })
      setMessageResult(result.recipients ? `Sent to ${result.recipients} student${result.recipients === 1 ? '' : 's'}.` : 'No students received the message.')
      form.reset()
      close()
    } catch (failure) {
      setMessageError(failure.message)
    } finally {
      setSendingMessage(false)
    }
  }

  async function updateStatus() {
    setError('')
    try {
      await onSave({ ...cohort, status: nextStatus })
    } catch (saveError) {
      setError(saveError.message)
    }
  }

  async function addSelectedStudent() {
    if (!studentId) return
    setError('')
    try {
      await onAddStudent(cohort.id, Number(studentId))
      setStudentId('')
    } catch (saveError) {
      setError(saveError.message)
    }
  }

  async function removeStudent(id) {
    setError('')
    try {
      await onRemoveStudent(cohort.id, id)
    } catch (saveError) {
      setError(saveError.message)
    }
  }

  return (
    <section className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4 border-b border-hub-line pb-5">
        <div className="flex items-start gap-3">
          <button type="button" onClick={onBack} aria-label="Back to cohorts" className="mt-1 grid size-9 shrink-0 place-items-center border border-hub-line bg-white hover:border-hub-purple hover:text-hub-purple"><ArrowLeft size={17} aria-hidden="true" /></button>
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-3">
              <h1 className="max-w-full break-words text-2xl font-semibold tracking-tight">{cohort.name || 'Untitled draft'}</h1>
              <StatusFlag status={cohort.status} />
            </div>
            <p className="mt-1 text-sm text-hub-muted">{cohort.is_shared ? 'Organization-wide' : branch?.name} · Updated {new Date(cohort.updated_at).toLocaleDateString()}</p>
          </div>
        </div>
        <div className="flex flex-wrap gap-2"><button type="button" onClick={onSessions} className="inline-flex min-h-10 items-center gap-2 border border-hub-line bg-white px-3 text-sm font-semibold hover:border-hub-purple hover:text-hub-purple"><ClipboardList size={15} aria-hidden="true" />Sessions & attendance</button>{canManage && <button type="button" onClick={onEdit} className="inline-flex min-h-10 items-center gap-2 border border-hub-line bg-white px-3 text-sm font-semibold hover:border-hub-purple hover:text-hub-purple"><Pencil size={15} aria-hidden="true" />Edit cohort</button>}</div>
      </div>

      {error && <p role="alert" className="border border-red-300 bg-red-50 px-3 py-2 text-sm text-red-900">{error}</p>}

      <div className="grid gap-8 xl:grid-cols-[minmax(0,1.3fr)_minmax(280px,0.7fr)]">
        <div className="space-y-7">
          <section>
            <h2 className="text-sm font-semibold">Cohort details</h2>
            <dl className="mt-3 grid gap-x-8 gap-y-4 border-y border-hub-line bg-white p-4 sm:grid-cols-2">
              {!cohort.is_shared && <DetailValue label="Branch">{branch?.name}</DetailValue>}
              {cohort.is_shared && <><DetailValue label="Participating branches">{(cohort.participating_branch_details ?? []).map((item) => item.name).join(', ')}</DetailValue><DetailValue label="Timezone">{cohort.timezone}</DetailValue></>}
              <DetailValue label="Program">{cohort.program_name ?? 'Not assigned'}</DetailValue>
              <DetailValue label="Assigned instructor">{instructor ? fullName(instructor) : 'Not assigned'}</DetailValue>
              <DetailValue label="Start date">{displayDate(cohort.start_date)}</DetailValue>
              <DetailValue label="End date">{displayDate(cohort.end_date)}</DetailValue>
              <div className="sm:col-span-2"><DetailValue label="Description">{cohort.description || 'No description added.'}</DetailValue></div>
            </dl>
          </section>

          <section className="border-y border-hub-line bg-white px-4 py-4">
            <div className="flex flex-wrap items-center justify-between gap-3"><h2 className="text-sm font-semibold">Sessions</h2><button type="button" onClick={onSessions} className="inline-flex min-h-10 items-center gap-2 bg-hub-purple px-3 text-sm font-semibold text-white hover:bg-hub-purple-dark"><Plus size={16} aria-hidden="true" />Create or view sessions</button></div>
          </section>

          {canSend && <section className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-3"><h2 className="text-sm font-semibold">Message students</h2><button type="button" onClick={() => { setMessageError(''); setComposingMessage(true) }} className="inline-flex min-h-10 items-center gap-2 border border-hub-line bg-white px-3 text-sm font-semibold hover:border-hub-purple"><Send size={15} aria-hidden="true" />Compose message</button></div>
            <p role="status" className="text-xs text-hub-muted">{messageResult}</p>
            {composingMessage && <Drawer title="Message students" busy={sendingMessage || busy} onClose={() => setComposingMessage(false)}>{(close) => <form onSubmit={(event) => sendMessage(event, close)} className="space-y-4 p-4 sm:p-6">
              {messageError && <p role="alert" className="border border-red-300 bg-red-50 px-3 py-2 text-sm text-red-900">{messageError}</p>}
              <label className="block text-sm font-medium">Title<input name="title" required maxLength={180} className="mt-1.5 min-h-10 w-full border border-hub-line px-3 text-sm focus:border-hub-purple focus:outline-none" /></label>
              <label className="block text-sm font-medium">Message<textarea name="message" required maxLength={4000} rows={3} className="mt-1.5 w-full resize-y border border-hub-line px-3 py-2 text-sm focus:border-hub-purple focus:outline-none" /></label>
              <div className="flex justify-end gap-2 border-t border-hub-line pt-4"><button type="button" disabled={sendingMessage || busy} onClick={close} className="min-h-10 px-3 text-sm font-semibold text-hub-muted">Cancel</button><button type="submit" disabled={sendingMessage || busy} className="inline-flex min-h-10 items-center gap-2 bg-hub-ink px-3 text-sm font-semibold text-white disabled:opacity-50"><Send size={15} aria-hidden="true" />Send message</button></div>
            </form>}</Drawer>}
          </section>}

          <section>
            <div className="flex flex-wrap items-end justify-between gap-3">
              <div>
                <h2 className="text-sm font-semibold">Student roster</h2>
                <p className="mt-1 text-xs text-hub-muted">{roster.length} enrolled</p>
              </div>
              {canManage && availableStudents.length > 0 && (
                <div className="flex w-full gap-2 sm:w-auto">
                  <label className="min-w-0 flex-1 sm:w-56">
                    <span className="sr-only">Select a student to enroll</span>
                    <select value={studentId} onChange={(event) => setStudentId(event.target.value)} className="min-h-10 w-full border border-hub-line bg-white px-2 text-sm focus:border-hub-purple focus:outline-none">
                      <option value="">Add existing student</option>
                      {availableStudents.map((student) => <option key={student.id} value={student.id}>{fullName(student)}</option>)}
                    </select>
                  </label>
                  <button type="button" disabled={!studentId || busy} onClick={addSelectedStudent} aria-label="Enroll selected student" className="grid min-h-10 min-w-10 place-items-center bg-hub-purple text-white hover:bg-hub-purple-dark disabled:cursor-not-allowed disabled:opacity-45"><Plus size={17} aria-hidden="true" /></button>
                </div>
              )}
            </div>
            <div className="mt-3 divide-y divide-hub-line border-y border-hub-line bg-white">
              {roster.map((student) => (
                <div key={student.id} className="flex min-h-14 items-center gap-3 px-3 py-2.5">
                  <span className="grid size-9 shrink-0 place-items-center bg-[#f0edf0] text-xs font-bold">{student.first_name[0]}{student.last_name[0]}</span>
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-sm font-semibold">{fullName(student)}</span>
                    <span className="block truncate text-xs text-hub-muted">{student.email}</span>
                  </span>
                  {canManage && <button type="button" disabled={busy || (cohort.status === 'READY' && roster.length <= 1)} onClick={() => removeStudent(student.id)} title={cohort.status === 'READY' && roster.length <= 1 ? 'A Ready cohort must keep one student' : `Remove ${fullName(student)}`} aria-label={`Remove ${fullName(student)} from cohort`} className="grid size-9 shrink-0 place-items-center text-hub-muted hover:bg-red-50 hover:text-red-800 disabled:cursor-not-allowed disabled:opacity-35"><Trash2 size={16} aria-hidden="true" /></button>}
                </div>
              ))}
              {roster.length === 0 && <p className="px-4 py-8 text-sm text-hub-muted">No students enrolled yet.</p>}
            </div>
          </section>
        </div>

        <aside className="space-y-5">
          {canManage && <section className="border border-hub-line bg-white p-4">
            <h2 className="text-sm font-semibold">Status management</h2>
            <label className="mt-4 block text-xs font-semibold uppercase text-hub-muted">Set status
              <select value={nextStatus} onChange={(event) => setNextStatus(event.target.value)} className="mt-1.5 min-h-11 w-full border border-hub-line bg-white px-3 text-sm font-normal normal-case text-hub-ink focus:border-hub-purple focus:outline-none focus:ring-2 focus:ring-hub-purple/15">
                {Object.entries(STATUS_LABELS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
              </select>
            </label>
            <button type="button" disabled={busy || nextStatus === cohort.status} onClick={updateStatus} className="mt-3 min-h-10 w-full bg-hub-ink px-3 text-sm font-semibold text-white hover:bg-neutral-700 disabled:cursor-not-allowed disabled:opacity-45">Save status</button>
            {nextStatus === 'READY' && cohort.status !== 'READY' && <p className="mt-3 text-xs leading-5 text-hub-muted">Ready requires complete details, an assigned instructor, and at least one student.</p>}
          </section>}
          <section className="border-y border-hub-line py-4">
            <h2 className="text-sm font-semibold">Cohort information</h2>
            <dl className="mt-3 space-y-3 text-sm">
              <DetailValue label="Created">#{cohort.id}</DetailValue>
              <DetailValue label="Instructor">{instructor ? fullName(instructor) : 'Unassigned'}</DetailValue>
              <DetailValue label="Roster size">{studentCount(roster.length)}</DetailValue>
            </dl>
          </section>
        </aside>
      </div>
    </section>
  )
}

function DetailValue({ label, children }) {
  return <div><dt className="text-xs font-semibold uppercase text-hub-muted">{label}</dt><dd className="mt-1 whitespace-pre-wrap text-sm leading-6 text-hub-ink">{children}</dd></div>
}