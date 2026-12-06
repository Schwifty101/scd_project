# Resource requests/limits

Initial values in `k8s/services/*.yaml` are guesses (req 50m/128Mi, limit 500m/512Mi; gateway, kb, scorer larger).
Run `scripts/smoke_test.sh` (or the eval job) then `scripts/measure_resources.sh`; it appends `kubectl top pods`
output below. Update the manifests from the measured numbers (limit ~ 2x peak, request ~ typical).
