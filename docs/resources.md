# Measured resources (2026-12-06 15:22 UTC)

Method: `kubectl top pods` (metrics-server) sampled every 8s for 60s under a synthetic LLM-free load: kb /search x4 threads, verdict /verdict x3, gateway /health x3, ui / x2 (counts below). Idle = before load.

Requests completed: {'ui': 24737, 'gateway': 19631, 'verdict': 20867, 'kb': 7242}

Rule: CPU request = max(2 x idle, 0.25 x peak) (steady-state, so the scheduler is not over-reserved by burst-only load); memory request = 1.25 x peak; CPU limit = 2 x peak (min 100m); memory limit = 2 x peak (min 128Mi). LLM-bound services (validators, scorer, ideation) wait on the network, so their CPU is low; memory limits keep headroom for large evidence prompts.

| pod | idle (cpu/mem) | peak under load | proposed requests | proposed limits |
|---|---|---|---|---|
| agentops | 8m / 52Mi | 14m / 52Mi | 20m / 80Mi | 100m / 128Mi |
| analyst | 8m / 56Mi | 12m / 56Mi | 20m / 80Mi | 100m / 128Mi |
| critic | 5m / 52Mi | 9m / 52Mi | 10m / 80Mi | 100m / 128Mi |
| gateway | 13m / 51Mi | 111m / 51Mi | 30m / 64Mi | 250m / 128Mi |
| ideation | 7m / 45Mi | 8m / 46Mi | 20m / 64Mi | 100m / 128Mi |
| kb | 10m / 47Mi | 948m / 55Mi | 240m / 80Mi | 1900m / 128Mi |
| orchestrator | 9m / 49Mi | 12m / 49Mi | 20m / 64Mi | 100m / 128Mi |
| postgres-0 | 24m / 20Mi | 955m / 69Mi | 240m / 96Mi | 1950m / 160Mi |
| redis | 9m / 3Mi | 25m / 5Mi | 20m / 32Mi | 100m / 128Mi |
| scorer | 9m / 43Mi | 11m / 43Mi | 20m / 64Mi | 100m / 128Mi |
| scouts | 9m / 41Mi | 11m / 41Mi | 20m / 64Mi | 100m / 128Mi |
| tools | 4m / 49Mi | 8m / 49Mi | 10m / 64Mi | 100m / 128Mi |
| ui | 1m / 6Mi | 396m / 12Mi | 100m / 32Mi | 800m / 128Mi |
| validators | 5m / 43Mi | 10m / 43Mi | 10m / 64Mi | 100m / 128Mi |
| verdict | 8m / 46Mi | 482m / 48Mi | 120m / 64Mi | 1000m / 128Mi |

**Manual override (gateway CPU request):** the rule gives 30m, but the HPA scales at 70% of the request, i.e. 21m, which
a handful of requests exceed (the autoscaler held 5 replicas on near-idle traffic). The request was raised to 100m so the
HPA reacts to real load. Limits are as measured; postgres/redis use the same rule.
