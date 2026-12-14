# Architecture and improvement priorities

## Current system

- React/Vite renders role-specific dashboards and screens. `frontend/src/services/api.js` loads a snapshot from Django and refreshes it after mutations. Vite proxies `/api/` to Django in development; production requires a same-origin API route.
- Django REST Framework uses session authentication and CSRF protection. `accounts` owns users, roles and managed accounts; `core` owns branches, cohorts, enrollment, sessions, attendance, assessments, results, certificates and notifications. PostgreSQL stores application records.
- Super Admins manage branches and accounts; Branch Admins manage their branch; Instructors work with assigned cohorts; Students access their own learning endpoints. Backend permissions and scoped querysets are the security boundary, not the navigation or onboarding checklist.
- The user model defaults to Student, but managed account creation explicitly selects a role. Branch Admins create Students and Instructors in their branch; Super Admins can also create Branch Admins. Managed accounts currently receive a temporary password from their administrator.
- A Ready cohort needs details, dates, an instructor and at least one enrolled student. Curriculum versions are branch-owned and immutable when published. If a published version is assigned, making the cohort Ready captures a snapshot; the current cohort wizard does not assign a curriculum.
- Certificates can be generated server-side with ReportLab or uploaded and verified using a public reference. Notifications are stored in the application; Web Push needs VAPID configuration and scheduled session reminders need an external scheduler.
- Onboarding tracks visited work areas in browser local storage, scoped by user and role. It is optional and is neither a server-side completion record nor a cross-device workflow.

## Priorities before production

1. **Deployment security:** replace development settings with environment-managed secrets, disable debug, configure allowed hosts, HTTPS, secure cookies and CSRF origins, and run Django's deployment checks. Set up backups, recovery tests, and controlled access to uploaded certificates and personal data.
2. **Account lifecycle:** introduce secure invitations or password reset, forced replacement of temporary passwords, and account-security access for all roles. Decide how inactive users and branch transfers affect access.
3. **Reliability and observability:** add structured error logging, health monitoring, audit trails for sensitive actions, automated database backups and operational ownership of the reminder scheduler and Web Push keys.
4. **API and performance:** the current snapshot makes multiple requests per cohort and session and refreshes after mutations. Measure load with realistic branches, then add scoped, paginated endpoints and targeted refreshes as needed. Ensure multi-request cohort saves communicate partial failure and can be retried.
5. **Product and quality:** decide curriculum ownership and whether readiness requires a curriculum; reconcile the curriculum UI with the API. Add end-to-end coverage for permissions, onboarding, enrollment, assessments and certificates across desktop and mobile, alongside accessibility testing and CI.
6. **Interface consistency:** extend the ruled, compact design system to empty, loading and error states; check contrast, keyboard focus, long names and narrow screens. Keep role-specific next actions visible without obscuring real work.

These are recommendations, not claims that the features or production controls already exist.