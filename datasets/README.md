# InfraWatch replay datasets

The supplied public samples are combined into two separate replay files:

```powershell
python infrastructure/simulation/build_domain_datasets.py
```

The command reads:

- `google-cluster/google-cell-a.csv` and `google-cluster/google-cell-b.csv`
- `nab/nab-disk-write.csv` and `nab/nab-network-in.csv`
- `loghub/loghub-openstack.csv` and `loghub/loghub-bgl.csv`

It generates:

- `cloud/cloud.csv` for `cloud-instance-01`
- `dc/dc.csv` for `dc-node-01`

Each output follows its matching Google Cluster cell's CPU and memory samples.
The Cloud dataset also contains peak NAB disk-write/network-in values and
OpenStack LogHub event, HTTP-status, and logged-latency values. The DC dataset
contains BGL LogHub event, severity, and anomaly-label counts.

All sources are mapped proportionally onto the corresponding Google trace's
24-hour, 287-sample replay axis. NAB values are the maximum source sample in
each mapped interval; LogHub events are counted in the mapped interval. This is
a synthetic alignment for demonstration, not a claim that the datasets describe
the same system or time period. In particular, NAB is AWS CloudWatch benchmark
data, and LogHub is historical log data; neither is live Cloud or physical DC
telemetry.

The generated output files are small and Compose reads them directly, so include
them in the repository when the replay services must work after cloning. They
can be regenerated from the six supplied inputs. The raw input files may remain
local; review each source dataset's attribution and terms before redistributing
them. Uptime, live container resources, and endpoint availability continue to
come from the lab's monitoring exporters, not these replay files.
