# Training Hub

Training Hub is a multi-branch church training management platform. It provides tools to manage branches, cohorts, students, instructors, sessions, teaching notes, attendance, assessments, assignments, graduation results, and certificates.

The project is split into a React/Vite frontend and a Django REST Framework backend, backed by PostgreSQL.

## Requirements

- Python 3
- Node.js and npm
- PostgreSQL

## Backend

Create and activate a virtual environment, then install the Python dependencies:

```sh
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Create `backend/.env` with the PostgreSQL connection settings for your local database:

```dotenv
DB_NAME=membershiphub_db
DB_USER=membershiphub_user
DB_PASSWORD=your-local-database-password
DB_HOST=127.0.0.1
DB_PORT=5432
```

Apply migrations and start Django:

```sh
python manage.py migrate
python manage.py runserver 127.0.0.1:8000
```

The programs migration creates an organization-wide Membership Training program and links existing cohorts to it without changing their sessions, attendance, results, or curriculum snapshots. Back up the database before applying migrations.

Run the backend tests with:

```sh
python manage.py test
```

To create a Training Hub application Super Admin, run this from the repository root and enter the password when prompted:

```sh
backend/.venv/bin/python backend/manage.py create_app_super_admin admin@example.com
```

This application account is separate from Django Admin access.

## Frontend

In a separate terminal, install the JavaScript dependencies and start Vite:

```sh
cd frontend
npm install
npm run dev
```

Build the frontend for production or run its linter with:

```sh
npm run build
npm run lint
node --test src/services/api.test.js
```

Vite proxies `/api/` requests to `http://127.0.0.1:8000`. Set `VITE_API_PROXY_TARGET` if Django is listening at a different address. The frontend uses session cookies and CSRF protection. For production, serve the frontend and Django API under the same origin, routing `/api/` to Django.

Sign in on the frontend using a Django account or a Training Hub application account.

Branch administrators can create cohorts, enroll students, and add sessions. Each session can contain a staff-only teaching note, assessments, assignments, and attendance records. Students can see published assessments and activated assignments for their enrolled cohorts.

Quizzes and examinations support Theory (written answer) questions with weighted rubric phrases, alongside single- and multiple-answer questions. The automatic score is the question's points multiplied by the matched weights divided by all weights; each phrase counts once. Matching ignores case, Unicode composition, and repeated whitespace, but does not infer meaning or synonyms. Published assessments retain their rubric snapshot. Authorized staff can review the matches and override scores with a reason; participants see scores only after release. Existing finalized graduation snapshots remain unchanged after a score correction and can be finalized again if needed. Older assessments labeled Theory remain available; choose Quiz or Examination when editing a legacy draft or making a new version.

Super Admins can create organization-wide or branch-owned programs; Branch Admins can create programs for their own branch and use organization-wide programs. Cohorts may select an active program while in Draft; the association is locked after Draft. For an organization-wide program, a Super Admin can create a shared cohort with at least two participating branches and a chosen timezone, without assigning a host branch. The instructor must belong to a participating branch. Participating branches and timezone are fixed after creation. Only Super Admins and the assigned instructor can manage or view the shared cohort; enrolled students can access their own learning activities. Program versions, standalone exam links, uploaded training materials, and the calendar are planned but not yet available.

Branch Admins, Instructors, and Students see an optional Getting started checklist on their dashboard. It records visits to relevant areas, not completion of the underlying tasks. Progress and dismissal are stored per account and role in the current browser; they do not sync across devices and can be cleared with browser data. The checklist can be reopened from the dashboard. Existing users also see it on a browser where it has not been dismissed.

See [Architecture and improvement priorities](docs/architecture.md) for system boundaries, known gaps, and deployment prerequisites. The checked-in Django settings are for local development and are not production-ready.

## Notifications and PWA

Training Hub can be installed from a supported browser. In Notifications, users can read cohort messages and control session reminders and browser notifications. Branch administrators and assigned instructors can send messages to enrolled students from the cohort page. Browser notifications require HTTPS (localhost is supported for development); on iOS, install the app to the Home Screen before enabling notifications.

In-app notifications work without Web Push configuration. To enable browser push, generate a private key once from the `backend` directory:

```sh
.venv/bin/python manage.py generate_web_push_keys "$HOME/.membershiphub-vapid.pem"
```

Keep the private key file secret and back it up securely. The command will not overwrite an existing key. Set the printed public key, the absolute path to the private key, and a contact address in `backend/.env`:

```dotenv
WEB_PUSH_PUBLIC_KEY=the-printed-public-key
WEB_PUSH_PRIVATE_KEY=/absolute/path/to/.membershiphub-vapid.pem
WEB_PUSH_SUBJECT=mailto:admin@example.com
```

Restart Django after changing the environment. Each user must grant notification permission and enable browser notifications on their device. Browser support and operating-system notification settings also apply.

Run the reminder command on the server every five minutes using your deployment scheduler or cron. Replace the paths with your actual backend directory and Python executable:

```cron
*/5 * * * * cd /absolute/path/to/membershiphub/backend && /absolute/path/to/membershiphub/backend/.venv/bin/python manage.py send_session_reminders
```

The command creates one reminder per student for a scheduled session starting within 24 hours, using the branch's timezone and each student's preferences. Repeated runs do not duplicate reminders. The scheduler must be running for automatic reminders to be created; Web Push and the in-app inbox do not schedule jobs themselves.