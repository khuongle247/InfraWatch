// Keep credentials out of argv and evidence. Only record responses and assertion results.
const newman = require("newman");
const { folder, ...variables } = JSON.parse(require("fs").readFileSync(0, "utf8"));
newman.run({
  collection: require(process.argv[2]),
  folder,
  envVar: Object.entries(variables).map(([key, value]) => ({ key, value })),
  timeoutRequest: 30000,
  reporters: []
}, (error, summary) => {
  if (error) throw error;
  const { stats, executions, failures } = summary.run;
  console.log(JSON.stringify({
    folder, newman: require("newman/package.json").version,
    requests: stats.requests.total, assertions: stats.assertions.total,
    failures: failures.map(f => f.error.message),
    responses: executions.map(({ item, request, response }) => ({
      name: item.name, method: request.method, url: request.url.toString(),
      status: response?.code, request_id: response?.headers.get("X-Request-ID"),
      body: response?.json()
    }))
  }));
});
