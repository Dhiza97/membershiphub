import assert from 'node:assert/strict'
import { afterEach, test } from 'node:test'
import { readFile } from 'node:fs/promises'
import { runInNewContext } from 'node:vm'
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { createServer } from 'vite'
import { api } from './api.js'
import viteConfig from '../../vite.config.js'

const originalFetch = globalThis.fetch
const originalDocument = globalThis.document

afterEach(() => {
  globalThis.fetch = originalFetch
  globalThis.document = originalDocument
})

function json(value, status = 200) {
  return new Response(JSON.stringify(value), { status, headers: { 'Content-Type': 'application/json' } })
}

test('development proxy preserves the browser host for CSRF origin checks', () => {
  assert.equal(viteConfig.server.proxy['/api'].changeOrigin, false)
})

test('student dashboard shows all upcoming sessions and its empty state', async () => {
  const server = await createServer({ server: { middlewareMode: true }, appType: 'custom' })
  try {
    const { DashboardScreen } = await server.ssrLoadModule('/src/pages/DashboardScreens.jsx')
    const snapshot = {
      sessions: Array.from({ length: 6 }, (_, index) => ({
        id: index + 1, title: `Session ${index + 1}`, cohort_name: 'Foundations',
        date: '2026-12-01', start_time: '18:00:00', end_time: '19:30:00', timezone: 'Africa/Accra',
      })),
      assessments: [], assignments: [], certificates: [],
    }
    const props = { snapshot, user: { application_role: 'STUDENT', username: 'student' } }
    const populated = renderToStaticMarkup(createElement(DashboardScreen, props))
    assert.match(populated, /Upcoming sessions/)
    assert.match(populated, /Session 6/)
    assert.match(populated, /Africa\/Accra/)
    assert.match(populated, /18:00–19:30/)
    const empty = renderToStaticMarkup(createElement(DashboardScreen, { ...props, snapshot: { ...snapshot, sessions: [] } }))
    assert.match(empty, /No upcoming sessions are scheduled/)
  } finally {
    await server.close()
  }
})

test('sign in uses CSRF and loads only the student endpoints', async () => {
  const calls = []
  globalThis.document = { cookie: 'csrftoken=test-token' }
  globalThis.fetch = async (path, options) => {
    calls.push({ path, ...options })
    if (path === '/api/health/') return json({ status: 'ok' })
    if (path === '/api/accounts/login/') return json({})
    if (path === '/api/accounts/me/') return json({ id: 7, username: 'student', application_role: 'STUDENT', branch: { id: 2, name: 'Branch' } })
    if (path === '/api/student/certificates/') return json([])
    if (path === '/api/student/assignments/') return json([{ id: 1, title: 'Reflection' }])
    if (path === '/api/student/sessions/') return json([{ id: 2, title: 'Welcome session', cohort_name: 'Foundations' }])
    if (path === '/api/student/assessments/') return json([{ id: 3, question_count: 1, attempt_details: [{ id: 4, assessment: 3, current_question_position: 0, current_question_deadline_at: null, status: 'IN_PROGRESS', question: { id: 9, question_type_snapshot: 'SINGLE', options: [] }, answers: [] }] }])
    throw new Error(`Unexpected request: ${path}`)
  }
  const result = await api.signIn({ username: 'student', password: 'password' })
  assert.equal(result.currentUser.branch, 2)
  assert.equal(result.attempts[0].student, 7)
  assert.equal(result.attempts[0].question.question_type, 'SINGLE')
  assert.deepEqual(result.assignments, [{ id: 1, title: 'Reflection' }])
  assert.deepEqual(result.sessions, [{ id: 2, title: 'Welcome session', cohort_name: 'Foundations' }])
  assert.equal(calls.find((call) => call.path === '/api/accounts/login/').headers['X-CSRFToken'], 'test-token')
  assert.equal(calls.some((call) => call.path === '/api/cohorts/'), false)
})

test('session creation omits an unset status and refreshes server data', async () => {
  let posted
  globalThis.document = { cookie: 'csrftoken=test-token' }
  globalThis.fetch = async (path, options) => {
    if (options.method === 'POST' && path === '/api/cohorts/1/sessions/') {
      posted = JSON.parse(options.body)
      return json({ id: 12 }, 201)
    }
    const responses = {
      '/api/accounts/me/': { id: 1, username: 'admin', application_role: 'SUPER_ADMIN', branch: null },
      '/api/accounts/users/': [], '/api/branches/': [], '/api/curricula/': [], '/api/assessments/': [],
      '/api/cohorts/': [{ id: 1, branch: 1, students: [] }],
      '/api/cohorts/1/sessions/': [], '/api/cohorts/1/graduation-requirements/': null,
      '/api/cohorts/1/results/': { cohort: { id: 1 }, requirements: null },
      '/api/cohorts/1/results/history/': [], '/api/cohorts/1/certificates/': [],
      '/api/cohorts/1/attendance-report/': { cohort: { id: 1 }, students: [] },
    }
    if (!(path in responses)) throw new Error(`Unexpected request: ${path}`)
    return json(responses[path])
  }
  const result = await api.saveSession({ cohort: 1, title: 'Meeting', status: null })
  assert.equal('status' in posted, false)
  assert.equal(result.attendanceReports[0].cohort.id, 1)
})

test('password changes use the authenticated CSRF-protected endpoint', async () => {
  let captured
  globalThis.document = { cookie: 'csrftoken=test-token' }
  globalThis.fetch = async (path, options) => {
    captured = { path, ...options }
    return json({ detail: 'Password changed successfully.' })
  }
  await api.changePassword({ old_password: 'old-password', new_password: 'new-password' })
  assert.equal(captured.path, '/api/accounts/password/change/')
  assert.equal(captured.method, 'POST')
  assert.equal(captured.headers['X-CSRFToken'], 'test-token')
  assert.deepEqual(JSON.parse(captured.body), { old_password: 'old-password', new_password: 'new-password' })
})

test('notification settings and cohort messages use CSRF-protected endpoints', async () => {
  const calls = []
  globalThis.document = { cookie: 'csrftoken=test-token' }
  globalThis.fetch = async (path, options) => {
    calls.push({ path, ...options })
    return json(path.includes('/cohorts/') ? { recipients: 2 } : { reminders_enabled: false })
  }
  await api.updateNotificationSettings({ reminders_enabled: false })
  const result = await api.sendCohortNotification(4, { title: 'Update', message: 'New venue' })
  assert.equal(result.recipients, 2)
  assert.equal(calls[0].path, '/api/notifications/settings/')
  assert.equal(calls[0].method, 'PATCH')
  assert.equal(calls[1].path, '/api/cohorts/4/notifications/')
  assert.equal(calls[1].headers['X-CSRFToken'], 'test-token')
  assert.deepEqual(JSON.parse(calls[1].body), { title: 'Update', message: 'New venue' })
})

test('service worker shows generic push content and does not cache API requests', async () => {
  const source = await readFile(new URL('../../public/sw.js', import.meta.url), 'utf8')
  const handlers = {}
  let shown
  const worker = {
    addEventListener(name, callback) { handlers[name] = callback },
    registration: { async showNotification(title, options) { shown = { title, ...options } } },
  }
  runInNewContext(source, { self: worker, URL })
  let responded = false
  handlers.fetch({ request: { mode: 'cors', url: 'https://example.test/api/notifications/' }, respondWith() { responded = true } })
  assert.equal(responded, false)
  let pending
  handlers.push({ data: { json: () => ({ body: 'You have a new notification.' }) }, waitUntil(promise) { pending = promise } })
  await pending
  assert.equal(shown.title, 'MembershipHub')
  assert.equal(shown.body, 'You have a new notification.')
  assert.equal(shown.data.url, '/?notifications=1')
})