# Measured resources (2026-12-06 15:17 UTC)

Method: `kubectl top pods` (metrics-server) sampled every 8s for 75s under a synthetic LLM-free load: kb /search x4 threads, verdict /verdict x3, gateway /health x3, ui / x2 (counts below). Idle = before load.

Requests completed: {'ui': 27395, 'gateway': 23005, 'verdict': 27111, 'kb': 10918}

Rule: CPU request = max(2 x idle, 0.25 x peak) (steady-state, so the scheduler is not over-reserved by burst-only load); memory request = 1.25 x peak; CPU limit = 2 x peak (min 100m); memory limit = 2 x peak (min 128Mi). LLM-bound services (validators, scorer, ideation) wait on the network, so their CPU is low; memory limits keep headroom for large evidence prompts.

| pod | idle (cpu/mem) | peak under load | proposed requests | proposed limits |
|---|---|---|---|---|
| agentops | 8m / 48Mi | 7m / 47Mi | 20m / 64Mi | 100m / 128Mi |
| analyst | 4m / 65Mi | 10m / 65Mi | 10m / 96Mi | 100m / 160Mi |
| critic | 5m / 43Mi | 10m / 43Mi | 10m / 64Mi | 100m / 128Mi |
| gateway | 8m / 67Mi | 97m / 67Mi | 30m / 96Mi | 200m / 160Mi |
| ideation | 3m / 58Mi | 6m / 58Mi | 10m / 80Mi | 100m / 128Mi |
| kb | 7m / 66Mi | 984m / 69Mi | 250m / 96Mi | 2000m / 160Mi |
| orchestrator | 5m / 51Mi | 15m / 51Mi | 10m / 64Mi | 100m / 128Mi |
| postgres-0 | 27m / 76Mi | 947m / 82Mi | 240m / 112Mi | 1900m / 192Mi |
| redis | 8m / 10Mi | 26m / 11Mi | 20m / 32Mi | 100m / 128Mi |
| scorer | 5m / 48Mi | 10m / 48Mi | 10m / 64Mi | 100m / 128Mi |
| scouts | 6m / 44Mi | 6m / 44Mi | 20m / 64Mi | 100m / 128Mi |
| tools | 6m / 48Mi | 8m / 48Mi | 20m / 64Mi | 100m / 128Mi |
| ui | 1m / 9Mi | 200m / 11Mi | 50m / 32Mi | 400m / 128Mi |
| validators | 6m / 49Mi | 10m / 49Mi | 20m / 64Mi | 100m / 128Mi |
| verdict | 5m / 42Mi | 492m / 44Mi | 130m / 64Mi | 1000m / 128Mi |
