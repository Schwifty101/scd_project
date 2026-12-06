# Jenkins (local, M14)

- Start: `scripts/jenkins_up.sh` (builds image, writes gitignored `jenkins/.env` with a random admin password and `jenkins/kubeconfig-for-jenkins.yaml`).
- URL http://localhost:8081, user `admin`, password in `jenkins/.env` (`JENKINS_ADMIN_PASSWORD`). Not in the repo.
- Job `idea-validator` is created by JCasC (`jenkins/casc.yaml`): Pipeline from SCM `file:///repo` (repo mounted read-only), branch `main`, `Jenkinsfile`, pollSCM every 2 min. A GitHub webhook cannot reach a laptop, hence polling.
- Jenkins checks out the COMMITTED `main`: commit before running. Set `REPO_DIR=/other/clone` to mount another repo at /repo.
- Kubeconfig: `k3d kubeconfig get idea` rewritten to `https://k3d-idea-serverlb:6443` (TLS verify skipped); the Jenkins container joins the `k3d-idea` docker network. Loaded as the file credential `kubeconfig`.
- Registry: builds run on the host docker daemon via the mounted socket, push to `localhost:5001`; the cluster pulls `k3d-registry:5000`.
- Runs: `scripts/jenkins_run.sh green|fail|deploy [logfile]`
  - green = `DEPLOY=false` (test, build, push); fail = `FORCE_FAIL=true` (Test fails, later stages not run); deploy = full pipeline.
- Test stage is a fast subset (ruff, verdict + common pytest). Gateway tests need embedded Postgres, which refuses to run as root, so they run in GitHub Actions only.
- Nightly evaluation stage runs only on the `H 2 * * *` timer with DEPLOY=true.
- Sample logs: `docs/jenkins/green_run.log`, `docs/jenkins/failing_run.log`.
