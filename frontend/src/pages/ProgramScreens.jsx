import { useState } from 'react'
import { Check, Pencil, Plus } from 'lucide-react'
import { Drawer } from '../components/Drawer.jsx'

const field = 'mt-1.5 min-h-11 w-full border border-hub-line bg-white px-3 text-sm font-normal text-hub-ink focus:border-hub-purple focus:outline-none focus:ring-2 focus:ring-hub-purple/15'

export function ProgramManager({ programs, branches, currentUser, busy, onSave }) {
  const [editing, setEditing] = useState(null)
  const [error, setError] = useState('')
  const isSuperAdmin = currentUser.application_role === 'SUPER_ADMIN'

  async function submit(event, close) {
    event.preventDefault()
    const values = new FormData(event.currentTarget)
    const input = {
      id: editing.id,
      name: values.get('name'),
      description: values.get('description'),
      is_active: editing.id ? values.get('is_active') === 'on' : true,
    }
    if (!editing.id && isSuperAdmin) input.branch = values.get('branch') ? Number(values.get('branch')) : null
    setError('')
    try {
      await onSave(input)
      close()
    } catch (failure) {
      setError(failure.message)
    }
  }

  function open(program) {
    setError('')
    setEditing(program)
  }

  return <section className="space-y-5">
    <div className="flex flex-wrap items-end justify-between gap-4 border-b border-hub-line pb-5">
      <div><h1 className="text-2xl font-semibold">Programs</h1><p className="mt-1 text-sm text-hub-muted">{programs.length} programs</p></div>
      <button type="button" onClick={() => open({ name: '', description: '', is_active: true })} className="inline-flex min-h-11 items-center gap-2 bg-hub-purple px-4 text-sm font-semibold text-white hover:bg-hub-purple-dark"><Plus size={17} aria-hidden="true" />Create program</button>
    </div>
    {editing && <Drawer title={editing.id ? 'Edit program' : 'Create program'} busy={busy} onClose={() => { setEditing(null); setError('') }}>{(close) => <form onSubmit={(event) => submit(event, close)} className="space-y-4 p-4 sm:p-6">
      {error && <p role="alert" className="border border-red-300 bg-red-50 px-3 py-2 text-sm text-red-900">{error}</p>}
      <label className="block text-sm font-medium">Program name<input className={field} name="name" required maxLength={180} defaultValue={editing.name} /></label>
      <label className="block text-sm font-medium">Description<textarea className={`${field} py-2`} name="description" rows={3} defaultValue={editing.description} /></label>
      {isSuperAdmin && !editing.id && <label className="block text-sm font-medium">Ownership<select className={field} name="branch" defaultValue=""><option value="">Organization-wide</option>{branches.filter((branch) => branch.is_active).map((branch) => <option key={branch.id} value={branch.id}>{branch.name}</option>)}</select></label>}
      {editing.id && <label className="flex min-h-10 items-center gap-2 text-sm"><input type="checkbox" name="is_active" defaultChecked={editing.is_active} className="size-4 accent-hub-purple" />Program is active</label>}
      <div className="flex justify-end gap-2 border-t border-hub-line pt-4"><button type="button" onClick={close} disabled={busy} className="min-h-10 px-3 text-sm font-semibold text-hub-muted disabled:opacity-50">Cancel</button><button type="submit" disabled={busy} className="inline-flex min-h-10 items-center gap-2 bg-hub-ink px-4 text-sm font-semibold text-white disabled:opacity-50"><Check size={16} aria-hidden="true" />Save program</button></div>
    </form>}</Drawer>}
    <div className="divide-y divide-hub-line border-y border-hub-line bg-white">
      {programs.map((program) => <article key={program.id} className="flex flex-wrap items-center justify-between gap-3 px-4 py-4">
        <div className="min-w-0"><h2 className="wrap-break-word text-sm font-semibold">{program.name}</h2><p className="mt-1 text-xs text-hub-muted">{program.branch_name ?? 'Organization-wide'} · {program.is_active ? 'Active' : 'Inactive'}</p>{program.description && <p className="mt-2 wrap-break-word text-sm text-hub-muted">{program.description}</p>}</div>
        {(isSuperAdmin || program.branch === currentUser.branch) && <button type="button" onClick={() => open(program)} aria-label={`Edit ${program.name}`} title="Edit program" className="grid size-10 shrink-0 place-items-center text-hub-muted hover:bg-[#f5eff5] hover:text-hub-purple"><Pencil size={16} aria-hidden="true" /></button>}
      </article>)}
      {!programs.length && <p className="px-4 py-8 text-sm text-hub-muted">No programs are available yet.</p>}
    </div>
  </section>
}