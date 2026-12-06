# 0002 Local cluster: k3d with k3s' built-in NetworkPolicy controller

Status: accepted

**Need:** NetworkPolicy (default-deny, egress only for `app=tools`) must be actually enforced, not just accepted by the API.

**Decision:** k3d (k3s) with defaults. k3s ships an embedded network-policy controller (kube-router's netpol) that is enabled unless `--disable-network-policy` is passed; flannel handles networking, kube-router enforces policy, including egress. So no Calico/Cilium install is needed. k3s also ships Traefik (ingress), metrics-server (`kubectl top`) and local-path storage (PVCs).

**Alternatives:** Calico/Cilium on k3d (needs `--flannel-backend=none --disable-network-policy`, extra install steps, more to break). Rejected: more moving parts for the same result.

**Verification:** `scripts/test_networkpolicy.sh` execs into a `kb` pod (internet must fail) and the `tools` pod (must succeed). If the first check ever passes the internet, the cluster is not enforcing; switch to Calico.
**Caveat:** policy targets pod IPs; traffic to the Traefik ingress comes from `kube-system` (explicit allow rule for `ui`).
