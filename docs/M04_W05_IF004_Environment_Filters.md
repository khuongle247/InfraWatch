# M04 W05 IF-004 — Environment Filter and UI/API Mapping

**Owner:** Phan Tấn Thuận — M04, Frontend Dashboard  
**Week:** W05 (29 Nov–05 Dec 2026, per the adjusted W05–W18 assignment plan)  
**Status:** Implemented as a client-side demo prototype; backend/API filtering is not implemented or verified.

## 1. Objective and boundary

Provide one shared **All / Local / Cloud Simulation / Data Center** scope for the existing React operations dashboard. The same selection must govern all in-scope screens and the notification feed, without presenting mock data as live telemetry. Keep React focused on operational inventory, status and alert context; reserve deep time-series exploration for Grafana.

This deliverable does not add an API client, backend routes, Prometheus/Grafana integration, authentication, or W06+ workflows. All environment selection and record filtering described below runs against the frontend's demo dataset.

## 2. Implemented behavior

| Area | W05 behavior |
|---|---|
| Shared state | `EnvironmentFilterProvider` wraps the hash-routed page in `App.jsx`, so changing route does not reset the selection. |
| Shared control | Header `EnvironmentFilter` offers `All`, `Local`, `Cloud Simulation`, and `Data Center` on every screen. |
| Overview | Host inventory, status distribution, host count, mean available host metrics, firing-alert count, search results and CSV rows use the selected scope. `null` metric values remain unavailable/blank rather than becoming zero. |
| Hosts | Inventory, state filtering, selected-host detail, host picker options and inventory denominator are restricted to the active scope. Changing scope reconciles the selected host to a valid record in that scope. |
| Containers / Services | Searchable inventory, status summaries, selection/detail panels and visible-record counts use the same environment metadata. |
| Alerts | Severity/state summaries, event list and selected-event details use the selected environment. |
| Notification feed | The shared header receives the alert records already restricted to the active scope. |
| Data boundary | Data is visibly marked DEMO/MOCK. No real-time, live API, Prometheus, or Alertmanager behavior is implied. |

### User flow

```text
Open any dashboard route
  -> choose All, Local, Cloud Simulation, or Data Center in the shared header
  -> current page's inventory, summaries and selection update to that scope
  -> open another Sidebar route; the selected scope remains active
  -> inspect related hosts / containers / services / alerts without cross-scope records
  -> export Overview CSV; only currently visible (scoped + searched) host rows are included
```

## 3. Mock metadata and source conventions

The frontend demo inventory is five sample hosts: one Local, two Cloud Simulation and two Data Center. Dependent containers, services, summary alerts and alert events inherit metadata from their owning host. The helper throws on an invalid host reference rather than silently assigning a default environment.

| Demo bucket | Host records | Sample topology metadata |
|---|---|---|
| Local (`local`) | `lab-core-01` | `site`, `cluster`, stable `node_id`, scrape `instance` |
| Cloud Simulation (`cloud`) | `lab-app-02`, `lab-db-01` | `site`, `cluster`, `node_id`, `instance`, simulated provider, region and zone |
| Data Center (`dc`) | `lab-node-03`, `lab-edge-01` | `site`, `cluster`, `node_id`, `instance`, simulated provider and rack |

Labels follow the M03 metric-label convention where applicable: lowercase `environment=local|cloud|dc`, plus `site`, `cluster`, stable `node_id`, and scrape `instance`; supporting topology may include `provider`, `region`, `zone`, `rack`, and `simulation`. These are sample labels only; they are not evidence of deployed cloud/DC infrastructure. RFC 5737 sample IP ranges are retained.

## 4. Component map and file mapping

```text
App
└── EnvironmentFilterProvider          shared selection, above current routed page
    └── current hash-routed Page
        └── DashboardLayout
            ├── Sidebar                 existing route navigation
            ├── Header
            │   ├── EnvironmentFilter   shared scope control
            │   └── NotificationMenu    scope-filtered alert summary
            └── Overview | Hosts | Containers | Services | Alerts
                └── existing page-local inventory / detail components
```

| Responsibility | Source |
|---|---|
| Provider lifetime and routing | [`App.jsx`](../frontend/src/App.jsx), [`EnvironmentFilterContext.jsx`](../frontend/src/contexts/EnvironmentFilterContext.jsx) |
| Selector and canonical options/filter helper | [`EnvironmentFilter.jsx`](../frontend/src/components/common/EnvironmentFilter.jsx), [`environments.js`](../frontend/src/utils/environments.js) |
| Shared shell and scoped notification feed | [`Header.jsx`](../frontend/src/layouts/Header.jsx), [`DashboardLayout.jsx`](../frontend/src/layouts/DashboardLayout.jsx) |
| Shared mock entities/topology | [`monitoringDemo.js`](../frontend/src/data/monitoringDemo.js) |
| Scoped screen calculations and details | [`Overview.jsx`](../frontend/src/pages/Overview.jsx), [`Hosts.jsx`](../frontend/src/pages/Hosts.jsx), [`Containers.jsx`](../frontend/src/pages/Containers.jsx), [`Services.jsx`](../frontend/src/pages/Services.jsx), [`Alerts.jsx`](../frontend/src/pages/Alerts.jsx) |
| Scoped Overview CSV serialization | [`demoHostsCsv.js`](../frontend/src/utils/demoHostsCsv.js) |
| Scope styling | [`w04-refresh.css`](../frontend/src/styles/w04-refresh.css) |

## 5. API and data-model mapping — unresolved, no live integration

The filter is intentionally client-side. It is not safe to map `local|cloud|dc` to a server parameter until M05 publishes the canonical response field and query semantics.

| UI selection / data | Frontend mock representation | Available team-contract evidence | W05 disposition |
|---|---|---|---|
| All | No mock predicate | No server semantics for unscoped dashboard aggregation confirmed in the current API materials | Show all five sample hosts client-side. |
| Local | `environment: "local"` | M03 label convention distinguishes `local`; M05 database `environment_type_enum` only has `CLOUD` and `ON_PREM` | Keep as mock bucket; mapping to database environment/records is unresolved. |
| Cloud Simulation | `environment: "cloud"` and `simulation: true` | M03 label convention distinguishes `cloud`; M05 schema has a cloud type but does not define this filter bucket's response/query behavior | Keep separate from real cloud; no production provider is asserted. |
| Data Center | `environment: "dc"` and simulated `rack` metadata | M03 label convention distinguishes `dc`; M05 schema has `ON_PREM` and DC/rack fields but no agreed API filter mapping | Keep as mock bucket; do not silently equate `dc` with all `ON_PREM`. |
| Hosts | `HOSTS` demo rows | M05 branch contract documents `/api/v1/hosts`; example payloads do not define the W05 three-bucket query contract | No request sent. |
| Containers | `CONTAINERS` demo rows | M05 branch contract documents `/api/v1/containers`; no confirmed environment filter contract | No request sent. |
| Active alerts | `ALERTS` / `ALERT_EVENTS` demo rows | M05 branch contract documents `/api/v1/alerts/active`; current backend implementation does not register it | No request sent. |
| Overview | Derived from visible `HOSTS` and `ALERTS` | M05 branch contract gives a candidate `/api/v1/metrics/overview`; filter behavior/response scope is unspecified | Derived from mock data only. |

### Contract/version conflict requiring M05 + M01 agreement

- The M05 repository branch `origin/feat/models-and-docs` at `7a4a74e` documents `/api/v1` and candidate overview/host/container/active-alert routes. Its database enum `environment_type_enum` is `CLOUD|ON_PREM`; this does not express all three M03 filter values by itself.
- M03's `origin/infra/metric-label-convention` at `96d0394` uses lowercase `local|cloud|dc` labels for metrics.
- M06's environment test material expects isolated Local/Cloud/DC sample scopes (1/2/2); another test-plan example mentions environment and node-list endpoints that are not in the M05 API contract.
- The earlier supplied W04 `API_Contract.docx` describes a different `/api` route/envelope/API-ID set than the current repository API document. This W05 implementation does not choose between these contracts or invent translation rules.
- The checked-in `backend/app/api/v1/router.py` registers only `/status`. The documented Phase 1 endpoints are not currently available from that router.

**Required before API integration:** M01/M05 confirm the canonical API base path, resource response environment field, query parameter/filter values, `All` semantics, simulation-vs-real-cloud distinction, and how the database's `CLOUD|ON_PREM` records map to `local|cloud|dc`. M06 can then align test fixtures to that contract. Until then, the prototype is mock-only.

## 6. React dashboard vs Grafana boundary

- **InfraWatch React:** environment-scoped operational overview, host/container/service inventories, status, alert context and navigation between related resources.
- **Grafana:** deep technical time-series analysis, metric exploration and drill-down.
- The Overview presents status distribution and demo summary values, not an advanced time-series investigation surface. The UI does not claim Grafana is linked or available from this prototype.

## 7. Validation/evidence index

Automated validation is recorded in [`docs/reports/M04_W05_IF004_Report.md`](./reports/M04_W05_IF004_Report.md). Focused test coverage verifies the 1/2/2 mock split, environment metadata propagation, cross-screen scope isolation, Overview scope and CSV null handling. Runtime/build/test results must be reported from the final validation run, not inferred from prior W03/W04 checks.

## 8. Week boundary

**IF-004 delivered:** shared client-side environment filter, consistent scope across current dashboard pages/notifications/Overview CSV, aligned mock metadata, React-vs-Grafana responsibility boundary, component/API mapping and contract-gap documentation.

**Deferred:** API contract resolution, API-client foundation and real API integration (planned W06 or later), new environment/topology product pages (W07 or later), live telemetry, authentication, real cloud/DC discovery and alert workflows. No backend, Docker, infrastructure, or W06–W18 implementation is included.
