# InfraWatch Frontend — React Structure and W03 Prototypes

This document records the frontend structure, W03 UI prototype scope, and the W05 shared environment-filter addition. All monitoring values on these screens are illustrative mock data; no monitoring backend or live service is connected. Contract-informed W04 static wireframes and the W05 environment-filter/API mapping are documented in [M04_W04_WIREFRAME_COMPONENT_MAP.md](./M04_W04_WIREFRAME_COMPONENT_MAP.md) and [M04_W05_IF004_Environment_Filters.md](./M04_W05_IF004_Environment_Filters.md).

## W03 prototype screens

| Screen | Route | React implementation | Prototype coverage |
|---|---|---|---|
| Overview Dashboard | `#/overview` | [`Overview.jsx`](../frontend/src/pages/Overview.jsx) | Existing overview, summary metrics, trends, host inventory, alerts and demo interactions |
| Host Monitoring | `#/hosts` | [`Hosts.jsx`](../frontend/src/pages/Hosts.jsx) | Host inventory, search/status filters, selected-host detail and illustrative metric history |
| Container Monitoring | `#/containers` | [`Containers.jsx`](../frontend/src/pages/Containers.jsx) | Summary cards, searchable/filterable container inventory and selected-container detail |
| Service Monitoring | `#/services` | [`Services.jsx`](../frontend/src/pages/Services.jsx) | Service health catalog, status filter, sample KPIs and selected-service detail |
| Alerts | `#/alerts` | [`Alerts.jsx`](../frontend/src/pages/Alerts.jsx) | Severity/state filters, event list and selected-alert context |

The static [Overview wireframe](./wireframes/overview-wireframe.html) and [Host wireframe](./wireframes/hosts-wireframe.html) remain design references. The five React screens above are the in-app prototypes. There is no separate static wireframe for Containers, Services or Alerts.

## Current source structure

```text
frontend/src/
├── App.jsx
├── main.jsx
├── components/
│   └── common/
│       ├── DemoBanner.jsx
│       ├── EnvironmentFilter.jsx
│       ├── Icon.jsx
│       ├── MetricCard.jsx
│       ├── PageHeading.jsx
│       ├── StatusBadge.jsx
│       └── SummaryStat.jsx
├── data/
│   └── monitoringDemo.js
├── contexts/
│   └── EnvironmentFilterContext.jsx
├── hooks/
│   └── useDashboardRoute.js
├── layouts/
│   ├── DashboardLayout.jsx
│   ├── Header.jsx
│   └── Sidebar.jsx
├── pages/
│   ├── Alerts.jsx
│   ├── Containers.jsx
│   ├── Hosts.jsx
│   ├── Overview.jsx
│   └── Services.jsx
├── services/                     # No API service implemented in W03
├── styles/
│   ├── hosts.css
│   ├── monitoring.css
│   ├── overview.css
│   └── w04-refresh.css
└── utils/
    ├── demoHostsCsv.js
    ├── environments.js
    ├── getDashboardPage.js
    └── getDashboardPage.test.js
```

### Component responsibilities

- **App and route hook:** [`App.jsx`](../frontend/src/App.jsx) maps the supported hash route to a page. [`useDashboardRoute.js`](../frontend/src/hooks/useDashboardRoute.js) initializes and follows hash changes; unknown routes resolve to Overview.
- **Shared shell:** [`DashboardLayout.jsx`](../frontend/src/layouts/DashboardLayout.jsx) composes the page frame, navigation, header and demo toast. [`Sidebar.jsx`](../frontend/src/layouts/Sidebar.jsx) provides links and selected-page state; [`Header.jsx`](../frontend/src/layouts/Header.jsx) retains the existing shared header and actions.
- **W05 environment scope:** [`EnvironmentFilterContext.jsx`](../frontend/src/contexts/EnvironmentFilterContext.jsx) owns the selected scope above the hash-routed page; [`EnvironmentFilter.jsx`](../frontend/src/components/common/EnvironmentFilter.jsx) exposes the shared selector in the header; [`environments.js`](../frontend/src/utils/environments.js) contains the canonical options and filter helper.
- **Pages:** `pages/` composes screen-specific UI. Page-local selection, search and filters stay with each prototype.
- **Reusable UI:** `Icon`, `MetricCard`, `StatusBadge`, `DemoBanner`, `PageHeading` and `SummaryStat` provide repeated visual patterns.
- **Mock data:** [`monitoringDemo.js`](../frontend/src/data/monitoringDemo.js) holds sample hosts, containers, services, alerts and overview metrics. It is not an API client.
- **Styles and utilities:** `overview.css` preserves the existing Overview/shared-shell styling; `hosts.css` styles Host Monitoring; `monitoring.css` styles the three new monitoring prototypes. `getDashboardPage.js` is the pure route resolver covered by the adjacent Vitest test.
- **W05 export utility:** [`demoHostsCsv.js`](../frontend/src/utils/demoHostsCsv.js) serializes only the Overview host rows passed to it; the page passes its currently scoped and searched rows.

## Navigation and user flow

```text
Any screen
  ├── Sidebar: Overview    → #/overview
  ├── Sidebar: Hosts       → #/hosts
  ├── Sidebar: Containers  → #/containers
  ├── Sidebar: Services    → #/services
  └── Sidebar: Alerts      → #/alerts

Overview host inventory → Hosts
Each monitoring list     → select an item → update its local detail panel

Shared header selector   → All / Local / Cloud Simulation / Data Center
                         → the selection applies to every route and the notification feed
```

Navigation uses the existing hash mechanism; no routing dependency was added. Every sidebar destination has an active state, page title and shared layout. The selected-item panels and filters are local prototype interactions, not persisted operations.

## W03 boundary

### Implemented

- Five reachable React prototype screens, including Overview and Host Monitoring.
- Shared page shell, navigation, common status/heading/stat/banner UI and route hook.
- Structured mock data, visible demo disclaimers, list filtering/search and detail panels for the three new screens.
- Responsive layouts, keyboard-focus styling and empty-result states for the new monitoring screens.
- Hash route mapping tests for all five pages and default/unknown-route behavior; server-render smoke tests for the Containers, Services and Alerts prototypes.

### W04 design follow-up

- Complete and review the wireframes/component map against the provided database and API contracts. The detailed screen-to-endpoint mapping, data-state rules, unresolved contract questions and review checklist are recorded in [M04 W04 Wireframe and Component Map](./M04_W04_WIREFRAME_COMPONENT_MAP.md).

### Deferred to W05 and later

- Real API contracts, backend integration, live Prometheus/host/container/service metrics and Alertmanager events.
- Production loading/error/retry states, authorization, persistent alert acknowledgement/resolution and real notification actions.
- Production charting, telemetry history, data refresh semantics and end-to-end operational behavior.
- Cross-browser/device acceptance and full accessibility review beyond the prototype checks.

No backend, Docker, infrastructure configuration or API integration is part of this W03 UI work.

### W05 IF-004 implementation

- The selected environment is shared across Overview, Hosts, Containers, Services, Alerts and the header notification feed. Host detail choices and each screen's list, summaries, selection, and Overview CSV follow the same client-side mock scope.
- Demo inventory uses the agreed canonical mock categories (1 Local, 2 Cloud Simulation, 2 Data Center) and attaches environment/topology labels to dependent demo records.
- The scope remains mock-only. The checked-in API contract has no confirmed environment filter parameter, and the current backend router exposes only `/status`; see the W05 mapping/report before planning API work.
- Full source-to-screen and contract caveats are documented in [M04 W05 IF-004 Environment Filters](./M04_W05_IF004_Environment_Filters.md).

## Local frontend checks

From the repository root:

```powershell
npm --prefix frontend run build
npm --prefix frontend test
npm --prefix frontend run dev
```

Open the Vite URL printed in the terminal (normally `http://localhost:5173`) and use the sidebar or the hash routes above.
