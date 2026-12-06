# Jenkins (local)

1. Make a kubeconfig reachable from a container (never commit it):
   `k3d kubeconfig get idea | sed 's#https://0.0.0.0:#https://host.docker.internal:#' > jenkins/kubeconfig-for-jenkins.yaml`
   (if TLS complains: add `--insecure-skip-tls-verify` via `kubectl config set-cluster ... --insecure-skip-tls-verify=true`.)
   Add `jenkins/kubeconfig-for-jenkins.yaml` to your local `.git/info/exclude`.
2. `docker compose -f jenkins/docker-compose.jenkins.yml up -d --build`
3. Open http://localhost:8081, password: `docker compose -f jenkins/docker-compose.jenkins.yml exec jenkins cat /var/jenkins_home/secrets/initialAdminPassword`; install suggested plugins.
4. Manage Jenkins > Credentials > Global > Add > **Secret file**, ID `kubeconfig`, upload the kubeconfig file from step 1.
5. New Item > Pipeline > "Pipeline script from SCM" > your repo URL, script path `Jenkinsfile`.
6. The registry `localhost:5001` must be reachable from the Jenkins container's docker daemon (shared socket: yes, host daemon).
   Cluster pulls images as `k3d-registry:5000` (see scripts/deploy.sh).

Triggers: pollSCM every ~2 min; nightly cron (`H 2 * * *`) additionally runs the evaluation stage.
For screenshots: green run = push a normal commit; failing run = commit a failing test on a throwaway branch (nothing is deployed because later stages are skipped).
Run "Build Now" manually does not trigger the nightly stage (only TimerTrigger does).
