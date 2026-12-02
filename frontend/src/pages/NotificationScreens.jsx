import { useEffect, useState } from 'react'
import { Bell, Check, Settings2 } from 'lucide-react'
import { api } from '../services/api.js'

function pushKey(value) {
  const padded = value + '='.repeat((4 - value.length % 4) % 4)
  const decoded = window.atob(padded.replace(/-/g, '+').replace(/_/g, '/'))
  return Uint8Array.from(decoded, (character) => character.charCodeAt(0))
}

export function NotificationScreen({ notifications, loadError, onMarkRead }) {
  const [settings, setSettings] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [deviceSubscribed, setDeviceSubscribed] = useState(false)
  const browserSupported = window.isSecureContext && 'Notification' in window && 'serviceWorker' in navigator && 'PushManager' in window

  useEffect(() => {
    let active = true
    api.getNotificationSettings().then((data) => {
      if (active) setSettings(data)
    }).catch((failure) => {
      if (active) setError(failure.message)
    })
    if (browserSupported) {
      navigator.serviceWorker.getRegistration().then((registration) => registration?.pushManager.getSubscription()).then((subscription) => {
        if (active) setDeviceSubscribed(Boolean(subscription))
      }).catch(() => {})
    }
    return () => { active = false }
  }, [browserSupported])

  async function updateSetting(field, value) {
    setBusy(true)
    setError('')
    try {
      const updated = await api.updateNotificationSettings({ [field]: value })
      setSettings((current) => ({ ...current, ...updated }))
    } catch (failure) {
      setError(failure.message)
    } finally {
      setBusy(false)
    }
  }

  async function enablePush() {
    setBusy(true)
    setError('')
    let createdSubscription = null
    try {
      if (!browserSupported) throw new Error('Browser notifications are unavailable on this device.')
      if (!settings?.push_configured) throw new Error('Browser notifications are not configured on the server.')
      const permission = await window.Notification.requestPermission()
      if (permission !== 'granted') throw new Error('Browser notification permission was not granted.')
      const registration = await navigator.serviceWorker.getRegistration()
      if (!registration?.pushManager) throw new Error('The app service worker is not ready. Reload and try again.')
      let subscription = await registration.pushManager.getSubscription()
      if (!subscription) {
        subscription = await registration.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: pushKey(settings.vapid_public_key) })
        createdSubscription = subscription
      }
      await api.subscribeToPush(subscription.toJSON())
      setDeviceSubscribed(true)
      setSettings((current) => ({ ...current, push_enabled: true }))
    } catch (failure) {
      if (createdSubscription) await createdSubscription.unsubscribe().catch(() => {})
      setError(failure.message)
    } finally {
      setBusy(false)
    }
  }

  async function markRead(id) {
    setError('')
    try { await onMarkRead(id) } catch (failure) { setError(failure.message) }
  }

  const unread = notifications.filter((notification) => !notification.read_at).length
  return <section className="space-y-6">
    <header className="flex flex-wrap items-end justify-between gap-3 border-b border-hub-line pb-5">
      <div><h1 className="text-2xl font-semibold">Notifications</h1><p className="mt-1 text-sm text-hub-muted">{unread} unread</p></div>
    </header>
    {(error || loadError) && <p role="alert" className="border border-red-300 bg-red-50 px-3 py-2 text-sm text-red-900">{error || loadError}</p>}
    <div className="grid gap-8 xl:grid-cols-[minmax(0,1fr)_320px]">
      <section className="min-w-0">
        <h2 className="mb-3 flex items-center gap-2 text-base font-semibold"><Bell size={17} aria-hidden="true" />Inbox</h2>
        {notifications.length ? <ul className="divide-y divide-hub-line border-y border-hub-line bg-white">{notifications.map((notification) => <li key={notification.id} className="flex items-start gap-3 px-4 py-4">
          <span className={`mt-2 size-2 shrink-0 ${notification.read_at ? 'bg-hub-line' : 'bg-hub-purple'}`} aria-hidden="true" />
          <div className="min-w-0 flex-1"><p className="wrap-break-word text-sm font-semibold">{notification.title}</p><p className="mt-1 whitespace-pre-wrap wrap-break-word text-sm leading-6">{notification.message}</p><p className="mt-2 text-xs text-hub-muted">{notification.cohort_name} · {new Date(notification.created_at).toLocaleString()}</p></div>
          {!notification.read_at && <button type="button" title="Mark as read" aria-label={`Mark ${notification.title} as read`} onClick={() => markRead(notification.id)} className="grid size-9 shrink-0 place-items-center border border-hub-line hover:border-hub-purple hover:text-hub-purple"><Check size={16} aria-hidden="true" /></button>}
        </li>)}</ul> : <p className="border-y border-hub-line bg-white px-4 py-8 text-sm text-hub-muted">No notifications yet.</p>}
      </section>
      <section className="min-w-0">
        <h2 className="mb-3 flex items-center gap-2 text-base font-semibold"><Settings2 size={17} aria-hidden="true" />Settings</h2>
        {settings ? <div className="divide-y divide-hub-line border-y border-hub-line bg-white">
          <label className="flex min-h-14 items-center justify-between gap-3 px-4 py-3 text-sm font-medium"><span>Cohort messages</span><input type="checkbox" checked={settings.messages_enabled} disabled={busy} onChange={(event) => updateSetting('messages_enabled', event.target.checked)} className="size-4 accent-hub-purple" /></label>
          <label className="flex min-h-14 items-center justify-between gap-3 px-4 py-3 text-sm font-medium"><span>Session reminders</span><input type="checkbox" checked={settings.reminders_enabled} disabled={busy} onChange={(event) => updateSetting('reminders_enabled', event.target.checked)} className="size-4 accent-hub-purple" /></label>
          <div className="space-y-2 px-4 py-3"><div className="flex items-center justify-between gap-3"><span className="text-sm font-medium">Browser notifications</span><span className="text-xs text-hub-muted">{settings.push_enabled && deviceSubscribed ? 'On' : 'Off'}</span></div>
            {!settings.push_configured ? <p className="text-xs text-hub-muted">Server setup required.</p> : !browserSupported ? <p className="text-xs text-hub-muted">Unavailable on this browser.</p> : settings.push_enabled && deviceSubscribed ? <button type="button" disabled={busy} onClick={() => updateSetting('push_enabled', false)} className="min-h-9 border border-hub-line px-3 text-xs font-semibold hover:border-hub-purple disabled:opacity-50">Turn off</button> : <button type="button" disabled={busy} onClick={enablePush} className="min-h-9 bg-hub-ink px-3 text-xs font-semibold text-white disabled:opacity-50">Enable on this device</button>}
          </div>
        </div> : <p className="border-y border-hub-line bg-white px-4 py-6 text-sm text-hub-muted">{error ? 'Settings unavailable.' : 'Loading settings...'}</p>}
      </section>
    </div>
  </section>
}