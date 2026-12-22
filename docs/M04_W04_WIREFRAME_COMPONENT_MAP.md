# InfraWatch M04 — W04 Wireframe and Component Map

**Owner:** Phan Tấn Thuận — M04, Frontend Dashboard Engineer  
**Prepared:** 2026-12-04  
**Status:** Wireframe direction approved by M04; cross-team review is not recorded. API/database mapping remains a draft based on the supplied documents.

## 1. Purpose and scope

W04 completes the wireframe and component map for the five W03 React prototype screens. This document maps those screens to the proposed database entities and REST endpoints so the design can be reviewed before implementation work that depends on the backend.

This is a frontend design deliverable only. It does not implement API calls, authentication, database behavior, Prometheus queries, Alertmanager integration, or incident operations. The existing React screens continue to use mock/demo data.

## 2. Source documents and contract assumptions

This mapping was prepared from the user-provided `Database.docx` and `API_Contract.docx` on 2026-12-04, and the repository's existing [Frontend Structure Proposal](./FRONTEND_STRUCTURE_PROPOSAL.md). The attached documents are design inputs; their contents have not been independently confirmed against a running backend or generated OpenAPI schema.

The W04 static wireframe set is available as [Overview](./wireframes/w04-overview.html), [Hosts](./wireframes/w04-hosts.html), [Containers](./wireframes/w04-containers.html), [Services](./wireframes/w04-services.html), and [Alerts](./wireframes/w04-alerts.html), using the shared [wireframe stylesheet](./wireframes/w04-wireframe.css). The old W03 static Overview/Host sketches remain unchanged as historical references. W04 controls are illustrative and do not call an API.

Design assumptions taken from the supplied API contract:

- The frontend calls the Backend REST API as its single gateway; it must not call Prometheus or Alertmanager directly.
- The supplied contract currently specifies `/api` as the base path. Confirm this against the canonical team contract before implementation.
- JSON fields use `snake_case`; enum values are uppercase; timestamps are UTC ISO 8601 and should be localized only for display.
- Single-object and list payloads use `data` and `meta`; paginated responses expose page, page size, total items, and total pages.
- Missing/unavailable metric values remain `null`, never silently converted to zero.
- Node/container metric ranges use an explicit metric whitelist and `[from, to)` time range. The UI must not accept or construct raw PromQL.
- Inventory can remain available in degraded mode while metrics are `null`/`UNKNOWN`; overview can return partial data with `data_sources` and warnings.
- PostgreSQL owns inventory, alert history and incidents; Prometheus owns time-series metrics; Alertmanager supplies active alert state.

## 3. Screen-to-data and endpoint map

| Screen / current route | Design content | Candidate endpoints from supplied contract | Data/entity notes |
|---|---|---|---|
| Overview — `#/overview` | Environment context; total/up/down/unknown nodes; container and service summaries; alerts/incidents; average resource usage; source health and warning context. | `GET /api/monitoring/overview` (API-017); optionally `GET /api/alerts/summary` (API-023) or `GET /api/incidents/summary` (API-029) only if the overview response does not provide the required summary. | Overview response includes `data_sources`; some values may be null if a source is degraded. Avoid showing a single unqualified “healthy” score unless its definition is agreed. |
| Hosts — `#/hosts` | Search/filterable and paginated node inventory; status; location/provider; optional CPU/RAM latest values; selected-node details and metric history. | `GET /api/nodes?include=latest_metrics` (API-004); `GET /api/nodes/{id}` (API-007); `GET /api/monitoring/nodes/{id}` (API-016); `GET /api/monitoring/nodes/{id}/range` (API-018); optional child lists API-008/009. | Inventory fields map to `nodes` and `environments`; latest metrics are optional and nullable. Use UUID `id` for resource routes and `node_id` as the business/Prometheus identity. |
| Containers — `#/containers` | Paginated inventory; name/image/node/status; optional current CPU/RAM; selected-container details and metric history. | `GET /api/containers?include=latest_metrics` (API-010); `GET /api/containers/{id}` (API-011); `GET /api/monitoring/containers/{id}` (API-019); `GET /api/monitoring/containers/{id}/range` (API-020). | Inventory maps to `containers` and its owning `nodes` row. Runtime state and metrics are distinct: a missing metric is not a stopped container. |
| Services — `#/services` | Environment and protocol filters; availability state; endpoint; linked nodes/containers; selected-service details. | `GET /api/services` (API-012); `GET /api/services/{id}` (API-013); optional node child list API-009. | Inventory maps to `services`, `service_nodes` and `service_containers`. Service health can be `UP`, `DOWN`, `DEGRADED` or `UNKNOWN`; do not infer it from one host alone. |
| Alerts — `#/alerts` | Active alert list and severity/state filters; alert context and linked resource; history view for firing/resolved events. | `GET /api/alerts` (API-021); `GET /api/alerts/summary` (API-023); `GET /api/alerts/{fingerprint}` (API-024); `GET /api/alerts/history` (API-025). | Active alerts originate from Alertmanager; alert history is persisted in PostgreSQL. Alert identity is `fingerprint`, not a UUID. Incident linkage can be displayed only when supplied by the contract/response. |

### Deferred incident workflow

The supplied contract defines a full Incident API (API-027–033), including a state machine, timeline, linked alerts and MTTA/MTTR. The current W03 prototype has an Alerts page, not a dedicated Incident page or workflow. M01 should decide whether W04 wireframes should include a separate Incident screen/flow or leave it to a later agreed scope; do not imply that acknowledging/resolving an alert is already implemented.

## 4. Component map

### Existing shared React components

| Component / group | Current responsibility | W04 design alignment |
|---|---|---|
| `DashboardLayout`, `Header`, `Sidebar` | Shared application shell and navigation. | Keep one shell across all five pages; preserve route and active navigation behavior. |
| `PageHeading` | Page title and supporting text. | Add environment/filter context in page-level controls without duplicating shell navigation. |
| `DemoBanner` | Identifies mock/demo content. | Keep visible until live API data is actually wired and verified. |
| `StatusBadge` | Shared status presentation. | Define explicit mappings for uppercase API enums, including `UNKNOWN` and `DEGRADED`; avoid treating unknown as down or healthy. |
| `MetricCard`, `SummaryStat` | Metric and summary presentation. | Show units, timestamp/source context where available, and a visible unavailable state for `null`. |
| `Icon` | Shared visual icon rendering. | Retain consistent icon usage; controls must also have text/accessible names. |

### Approved React prototype visual refinement

The approved visual direction has also been applied to the existing React prototype without introducing API calls or changing its route model:

- The Overview hero now presents a host-state snapshot based on the mock inventory and explicitly states that live integrations are not connected; it does not display an unqualified infrastructure health score.
- Metric cards use a `DEMO` label rather than a live-looking signal indicator. Missing host values remain an em dash in the inventory and are exported as blank CSV cells, not zero.
- A shared W04 visual layer refines the application shell, page spacing, cards, list/detail views, focus states and responsive layouts across Overview, Hosts, Containers, Services and Alerts.
- The affected source files are `frontend/src/pages/Overview.jsx`, `frontend/src/components/common/MetricCard.jsx`, `frontend/src/App.jsx` and `frontend/src/styles/w04-refresh.css`.

These are presentation and mock-data safeguards only. They do not verify API response compatibility or make monitoring data live.

### Page-level composition proposed for implementation after design review

```text
DashboardLayout
├── OverviewPage
│   ├── EnvironmentContext
│   ├── SummaryMetricGrid
│   ├── DataSourceHealth
│   └── RecentAlertsAndIncidents
├── HostsPage
│   ├── InventoryToolbar
│   ├── PaginatedResourceTable
│   ├── NodeDetailPanel
│   └── MetricHistoryPanel
├── ContainersPage
│   ├── InventoryToolbar
│   ├── PaginatedResourceTable
│   ├── ContainerDetailPanel
│   └── MetricHistoryPanel
├── ServicesPage
│   ├── InventoryToolbar
│   ├── PaginatedResourceTable
│   └── ServiceDetailPanel
└── AlertsPage
    ├── AlertFilters
    ├── ActiveAlertList
    ├── AlertHistoryList
    └── AlertDetailPanel
```

The names above describe design responsibilities, not a claim that these components already exist in source. Keep page-specific behavior in the page or a domain-specific child; extract shared table/filter/detail components only where the actual interactions and data shape are genuinely shared.

### Shared data-state components to plan

- **Loading state:** skeleton or progress feedback localized to the affected page/section.
- **Empty state:** distinguish “no matching records” from “no records returned”.
- **Error state:** show the Backend error message/code and request ID when available; provide retry only when a retry action is implemented.
- **Partial/degraded state:** show the affected source and warning while preserving usable inventory or other source data.
- **Null metric state:** display “N/A”/unavailable with context; do not render `0`, a fabricated chart point, or a healthy badge.
- **Pagination:** follow `page`/`page_size` and server totals; never silently imply all records are loaded.

## 5. Interaction and responsive wireframe rules

1. Keep the environment/filter context visible and consistent when the user moves between inventory and detail views.
2. Keep search, filters, sort and pagination in the list context. Reset or reconcile the current page when a filter changes.
3. Selecting a resource updates its detail panel; provide a clear selected state and keyboard-operable controls.
4. On narrow viewports, stack list and detail content vertically; keep essential status and identity visible before secondary metadata.
5. Label chart range, units and collection time. Show an explicit empty/unavailable state when the series is absent or partial.
6. Alerts should distinguish severity from lifecycle state. History should distinguish a resolved historical record from an active alert.
7. Do not expose actions such as acknowledge, resolve, create incident, or edit inventory as working controls until the relevant endpoint, permissions and behavior are implemented.

## 6. Contract questions to resolve before API implementation

| Question | Why it affects the UI | Suggested owner |
|---|---|---|
| Is the canonical base path `/api` or `/api/v1`? The supplied contract says `/api`; an earlier repository contract/example uses `/api/v1`. | Determines the shared API client base URL and all endpoint links. | M01 + M05 |
| Which Alert state enum applies to active alerts versus persisted history? The database document lists `FIRING`, `INHIBITED`, `SUPPRESSED`, `RESOLVED`, while its `alert_history.status` description says `FIRING` or `RESOLVED`. | Determines filter choices, badge labels and active/history separation. | M03 + M05 |
| Are the supplied response envelopes and endpoint schemas the final generated OpenAPI contract? | UI adapters/types depend on exact payload shape, especially list pagination and `data_sources`. | M05 |
| Which metric values are included by default, and how should `collected_at` freshness be communicated? | Prevents misleading current-value cards and charts. | M03 + M05 |
| Is Incident in W04 design scope, and should it be a separate page or a linked detail flow from Alerts? | Prevents silently expanding the Alerts prototype into incident management. | M01 |
| Which environment/role is available in MVP, and is auth actually disabled? | Affects filter defaults and whether protected actions/profile UI can be shown. | M01 + M05 |

## 7. W04 completion checklist

- [x] Create a contract-informed static wireframe for each of the five existing screens.
- [x] Provide a consistent shared shell, responsive navigation and shared visual system across the W04 wireframes.
- [x] Map the screens to the supplied API/database model.
- [x] Record shared and page-specific component responsibilities.
- [x] Specify nullable, degraded, error, pagination and responsive design behavior.
- [x] Record contract conflicts and decisions that require team confirmation without blocking the design deliverable.
- [ ] Team review/approval by M01, M03, M05 and M06; approval is not claimed.

## 8. Week boundary

- **W04 deliverable prepared:** five contract-informed static wireframes, component map, endpoint/entity mapping, data-state rules, and a review checklist. Team approval remains a coordination step, not a completed action.
- **W05–W06:** establish the agreed React foundation/layout/components as assigned in the 18-week plan.
- **W07 onward:** API/metrics integration when the backend contract and endpoints are ready. The W04 design does not claim integration or live monitoring behavior.

## 9. Validation performed

- Opened all five W04 wireframe HTML pages in the integrated browser; each page rendered its expected title, navigation and screen content.
- Checked the shared stylesheet and compact layout at the browser's effective 631px viewport: mobile navigation was visible and document width matched viewport width on all five pages (no page-level horizontal overflow).
- Current React validation: production build passed; all 11 Vitest tests passed; the Vite development server returned HTTP 200.
- A React browser-rendering check was attempted but could not start because the local Playwright Chromium executable is not installed. No React desktop/mobile screenshot or viewport-overflow result is claimed.
- This is not a full device/browser matrix, accessibility audit, backend contract test, or team acceptance.

## 10. References

- User-provided `Database.docx`, reviewed 2026-12-04.
- User-provided `API_Contract.docx`, reviewed 2026-12-04.
- [Frontend structure and W03 prototypes](./FRONTEND_STRUCTURE_PROPOSAL.md).
- [Repository API contract](./api/API_CONTRACT.md) — compare with the supplied contract before implementation.

## W05 addendum — contract/source reconciliation

The W04 mapping above remains a record of the supplied design documents; it must not be read as a claim that those candidate routes have been implemented. W05 IF-004 adds a client-side mock environment scope and records the source conflicts in [M04 W05 IF-004 Environment Filters](./M04_W05_IF004_Environment_Filters.md).

At W05 implementation time, the M05 branch contract uses `/api/v1` and documents the Phase 1 overview, host, container and active-alert routes, while its database environment enum is only `CLOUD`/`ON_PREM`. The M03 metric-label convention distinguishes `local`/`cloud`/`dc`; M06 test material also describes three isolated categories. The supplied W04 API document and those repository references do not yet define one mutually consistent API filter/response contract. The frontend therefore applies the agreed categories to structured demo metadata only; it does not invent an API query parameter, translate the database enum silently, or claim live filtering. M05 must publish the accepted environment field/query semantics before API integration.

The checked-in backend router currently registers only `/status` under API v1. The W04 endpoint map above and the M05 branch examples are design references, not proof of available runtime endpoints.
