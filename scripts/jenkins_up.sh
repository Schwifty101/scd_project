#!/usr/bin/env bash
# usage: scripts/jenkins_up.sh   - generate gitignored secrets, build and start Jenkins on :8081
set -euo pipefail
cd "$(dirname "$0")/../jenkins"
[ -f .env ] || echo "JENKINS_ADMIN_PASSWORD=$(openssl rand -hex 16)" > .env
# kubeconfig rewritten to the in-network API server address (self-signed cert name differs -> skip verify)
k3d kubeconfig get idea | sed -E 's#https://[^:]+:[0-9]+#https://k3d-idea-serverlb:6443#' > kubeconfig-for-jenkins.yaml
KUBECONFIG=kubeconfig-for-jenkins.yaml kubectl config set-cluster k3d-idea --insecure-skip-tls-verify=true >/dev/null
KUBECONFIG=kubeconfig-for-jenkins.yaml kubectl config unset clusters.k3d-idea.certificate-authority-data >/dev/null
docker compose -f docker-compose.jenkins.yml --env-file .env up -d --build
until curl -fs -o /dev/null http://localhost:8081/login; do sleep 3; done
echo "Jenkins up: http://localhost:8081 (user admin, password in jenkins/.env)"
