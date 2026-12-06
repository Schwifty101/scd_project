#!/usr/bin/env bash
# Local k3d cluster + registry. NetworkPolicy is enforced by k3s' built-in kube-router
# network policy controller (on by default) - see docs/decisions/0002-cluster-networkpolicy.md
set -euo pipefail
k3d registry list 2>/dev/null | grep -q k3d-registry || k3d registry create registry --port 5001
k3d cluster list 2>/dev/null | grep -q '^idea ' || k3d cluster create idea \
  --registry-use k3d-registry:5000 \
  -p "8080:80@loadbalancer" --wait
kubectl config use-context k3d-idea
kubectl get nodes
