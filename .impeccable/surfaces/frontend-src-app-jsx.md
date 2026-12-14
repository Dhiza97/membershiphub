---
version: 1
slug: "frontend-src-app-jsx"
primary_target: "frontend/src/App.jsx"
related_targets: []
---

# MembershipHub admin

## Scope
Operate authenticated workflows for Super Admins, Branch Admins, Instructors, and Students.

## Audience
Branch Admins prepare branch-scoped cohorts; Super Admins oversee branches and accounts. Instructors manage assigned classes, while students access learning activities and certificates.

## Direction contract
THESIS: A fixed-cell status board makes cohort ownership, dates, instructors, and readiness immediately comparable.
OWN-WORLD: Ink table cells, clean white surfaces, MembershipHub purple for active navigation, yellow for live status, and a consistent fixed-column grid.
STORY: An administrator scans the branch board, opens a cohort, completes details, assigns one instructor, enrolls existing students, and confirms readiness.
FIRST VIEWPORT: Branch navigation anchors the left; a compact page header and filters sit above a dense sortable cohort board; the primary create action stays visible at the heading.
FORM: Membership Status Board, selected challenger, Impeccable seed b987710e, source signals-instruments-split-flap-concourse.
FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance

## Constraints
Use the Django API as the source of truth. Curricula are branch-owned; published versions are immutable. A cohort captures an assigned version when marked Ready, but the current wizard does not select one. Enroll existing students only. Preserve role and branch restrictions and support keyboard and mobile layouts.
