# M04 W05 IF-004 — Implementation and Validation Report

**Prepared:** 2026-12-04  
**Contributor:** Phan Tấn Thuận — M04, Frontend Dashboard  
**Branch checked:** `feat/phan-tan-thuan-frontend`  
**Scope:** W05 IF-004 only. No commit, push, merge, or backend change was made.

## 1. Executive summary

Implemented a shared **All / Local / Cloud Simulation / Data Center** selector across the existing React operations dashboard. The selection applies consistently to Overview, Hosts, Containers, Services, Alerts, the shared notification feed, summary counts, selected details, and Overview CSV output. Demo data now carries the agreed environment/topology metadata for the canonical one-Local, two-Cloud, two-Data-Center fixture.

This is a **client-side mock-data prototype**, not a live monitoring feature. The backend/API work is blocked by contract and implementation gaps documented below; no API filter parameter or endpoint was invented.

## 2. Work completed

- Added shared environment state and a reusable selector; placed state above the hash-routed page so it survives navigation.
- Scoped page inventories, aggregates, filters, selected details, notification rows and Overview CSV to the active scope.
- Scoped the Hosts dropdown itself (it no longer offers hosts from another environment) and reconciled a selected host when the environment changes.
- Aligned host metadata and related container/service/alert demo records to canonical `environment`, `site`, `cluster`, `node_id`, and `instance` labels, with simulation/provider/region/zone/rack examples where relevant.
- Added a narrow `.gitignore` exception so the frontend mock-data source under `frontend/src/data/` is not hidden by the root Docker-volume `data/` ignore rule.
- Retained unavailable metrics as `null`/blank rather than interpreting them as zero.
- Positioned React as the operational dashboard and Grafana as the deep metric-analysis tool.
- Added technical component/API mapping and this report; updated the existing W04 mapping and React structure documentation with W05 scope and contract caveats.

## 3. Changed files

### Source and tests

- `frontend/src/App.jsx`
- `frontend/src/contexts/EnvironmentFilterContext.jsx` (new)
- `frontend/src/components/common/EnvironmentFilter.jsx` (new)
- `frontend/src/utils/environments.js` (new)
- `frontend/src/utils/demoHostsCsv.js` (new)
- `frontend/src/data/monitoringDemo.js` (source file made visible to Git by the `.gitignore` exception)
- `frontend/src/layouts/Header.jsx`
- `frontend/src/layouts/DashboardLayout.jsx`
- `frontend/src/components/common/MetricCard.jsx`
- `frontend/src/components/common/StatusBadge.jsx`
- `frontend/src/pages/Overview.jsx`
- `frontend/src/pages/Overview.test.jsx`
- `frontend/src/pages/Hosts.jsx`
- `frontend/src/pages/Containers.jsx`
- `frontend/src/pages/Services.jsx`
- `frontend/src/pages/Alerts.jsx`
- `frontend/src/pages/monitoringPages.test.jsx`
- `frontend/src/styles/hosts.css`
- `frontend/src/styles/w04-refresh.css`

### Documentation

- `docs/M04_W05_IF004_Environment_Filters.md` (new)
- `docs/reports/M04_W05_IF004_Report.md` (new)
- `docs/FRONTEND_STRUCTURE_PROPOSAL.md`
- `docs/M04_W04_WIREFRAME_COMPONENT_MAP.md`
- `.gitignore` (unignore the frontend mock-data source file)

### Screenshot files

- `docs/reports/evidence/M04_W05_IF004/01-overview-all.png`
- `docs/reports/evidence/M04_W05_IF004/02-hosts-all.png`

Other W04 files already present in the worktree were left intact.

## 4. Validation evidence

| Check | Result | Evidence / qualification |
|---|---|---|
| Branch | PASS | `git branch --show-current` reported `feat/phan-tan-thuan-frontend`. |
| Focused frontend tests | PASS | `npm --prefix frontend test`: 3 test files passed, 16 tests passed after fixing a leaked cross-environment Host selector. |
| `git diff --check` | PASS | No whitespace errors reported after source/documentation edits. |
| Production build | PASS | `npm --prefix frontend run build`: Vite transformed 55 modules and generated production assets successfully. |
| Full standalone validation plan | PASS | `typescript_validate_runtime`, standalone: build, Vitest (16/16) and Vite dev-server HTTP 200 all passed. Result is recorded at `frontend/.tsupgrader/runtime-validation/standalone-result.json`. |
| Browser filter/navigation check | PASS | Integrated browser against Vite: Cloud selection persisted on Hosts, Containers, Services and Alerts; no Local/DC host names appeared; notification menu showed 1 Cloud demo alert; DC showed its two hosts; All returned five Overview hosts. |
| Responsive overflow check | PASS | All five routes had document width equal to client width at requested browser sizes 1024×900, 614×1024 and 312×844 (browser-reported client widths varied from 371 to 1280 due to its viewport scaling). A narrow Host selector and a mid-width header overflow were found and corrected before the final pass. |
| Screenshot evidence | Captured | Two readable Edge headless screenshots are saved below. Both show the All scope; the per-environment state was checked separately in the integrated browser flow. |
| Recorded Playwright flow | Blocked | Pinned Playwright toolchain was absent and installation was not approved. No recorded browser test was generated; manual integrated-browser checks above were still completed. |
| Backend/API integration | Not available / not claimed | Current checked-in router registers `/status` only; no environment filtering endpoint or query contract is implemented. |

The standalone validation tool updated `frontend/.tsupgrader/runtime-validation/standalone-result.json` with the final run result.

The focused tests verify: 1 Local + 2 Cloud + 2 DC sample distribution; environment metadata on dependent demo records; cross-screen Cloud isolation; selected-environment Overview summary; and CSV rows scoped to Data Center with unavailable metrics left blank. The first run exposed that the Hosts detail selector still listed records from other environments; it was corrected to only render `environmentHosts`, and the rerun passed. Browser checks exposed two narrow responsive overflow cases; the Hosts selector now stacks on small screens and the shared header uses a second row at intermediate widths.

### Screenshot evidence

The saved image files capture the app shell and key UI in its default **All** scope. They are real browser screenshots, not mockups:

![Overview Dashboard — All demo environments](./evidence/M04_W05_IF004/01-overview-all.png)

![Host Monitoring — All demo environments](./evidence/M04_W05_IF004/02-hosts-all.png)

## 5. Contract findings and blocked verification

1. M03 metric-label material defines `environment=local|cloud|dc`; M05 database schema material has only `CLOUD|ON_PREM`. The mapping from database records to three dashboard buckets is not defined.
2. The M05 branch API document uses `/api/v1`; the supplied W04 `API_Contract.docx` describes a different `/api` route/envelope/API-ID set. The W05 UI does not choose a canonical API or invent filter query semantics.
3. M06 test material expects isolated Local/Cloud/DC samples, while its example endpoints do not appear in the M05 API contract.
4. The checked-in API v1 router exposes only `/status`; therefore candidate host/container/active-alert/overview routes cannot be validated against a running backend.
5. Consequently, API requests, contract tests, live-data checks and backend-driven filtering were not performed. Resolution owners: M01/M05 (canonical API and environment mapping), with M06 updating verification cases after agreement.

## 6. Acceptance checklist

- [x] Shared selector has All / Local / Cloud Simulation / Data Center options.
- [x] Selected scope applies across current React screens and notification feed.
- [x] Overview summary and CSV export are scoped consistently.
- [x] Host selection/details and dropdown options cannot leak a record from another environment.
- [x] Mock metadata follows the agreed label approach and 1/2/2 fixture.
- [x] React operational-dashboard vs Grafana analysis boundary is stated.
- [x] Technical design, user flow, component map and API limitations documented.
- [x] No Backend, Docker, main branch, commit, push or merge work.
- [x] Final production build and focused test suite pass.
- [x] Standalone validation plan passes: 3 assertions passed, 0 failed, 0 skipped.
- [x] Browser filter/navigation and responsive overflow checks; screenshots saved in `docs/reports/evidence/M04_W05_IF004/`.

## 7. Run locally and capture your own screenshot

From the repository root in PowerShell:

```powershell
npm --prefix frontend run dev
```

Open the Vite URL printed in the terminal (normally `http://localhost:5173`). Use the header selector on Overview, then navigate to Hosts, Containers, Services and Alerts to verify the selected scope remains active. Capture each view with the selector visible. For a reproducible UI check, use a browser viewport at desktop width, then a narrow mobile width; the desktop build and responsive CSS do not by themselves prove pixel-level behavior.

## 8. Team references reviewed

- Adjusted W05–W18 assignment workbook supplied by the user; IF-004 is the scope authority for this work.
- M03 metric-label convention: `origin/infra/metric-label-convention` at `96d0394`.
- M05 API/database model material: `origin/feat/models-and-docs` at `7a4a74e`.
- M06 RTM/test cases: `origin/docs/rtm-and-test-cases` at `3d5d9ac`; test plan branch `origin/docs/sync-test-plan-srs-v1` at `5ec8f56`.
- M01 scope is present on the local `origin/main` ref; where it differs from the adjusted workbook, this report uses the newer user-supplied W05–W18 assignment plan.

See [the W05 environment/API mapping](../M04_W05_IF004_Environment_Filters.md) for field and endpoint detail.
