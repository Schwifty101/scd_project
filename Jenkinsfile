pipeline {
  agent any
  triggers { pollSCM('H/2 * * * *'); cron('H 2 * * *') }
  environment {
    REGISTRY_PUSH = 'localhost:5001'   // registry as seen by the Jenkins host/docker daemon
    SERVICES = 'gateway orchestrator scouts tools kb analyst ideation validators scorer verdict critic agentops'
  }
  stages {
    stage('Checkout') {
      steps { checkout scm
        script { env.TAG = sh(returnStdout: true, script: 'git rev-parse --short=7 HEAD').trim() } }
    }
    stage('Test (fast)') {
      steps {
        sh '''
          python3 -m venv .ci && . .ci/bin/activate
          pip install -q -r requirements-dev.txt ./common
          ruff check .
          for s in $SERVICES; do
            [ -d services/$s/tests ] || continue
            [ -f services/$s/requirements.txt ] && pip install -q -r services/$s/requirements.txt
            (cd services/$s && PYTHONPATH=. python -m pytest -q -x) || exit 1
          done
          pytest eval/retrieval -q
        '''
      }
    }
    stage('Build and push') {
      steps { sh 'scripts/build_push_images.sh $TAG' }
    }
    stage('Deploy to test cluster') {
      steps {
        withCredentials([file(credentialsId: 'kubeconfig', variable: 'KUBECONFIG')]) {
          sh 'scripts/deploy.sh $TAG'
        }
      }
    }
    stage('Smoke test') {
      steps {
        withCredentials([file(credentialsId: 'kubeconfig', variable: 'KUBECONFIG')]) {
          sh 'scripts/smoke_test.sh'
        }
      }
    }
    stage('Nightly evaluation') {
      when { triggeredBy 'TimerTrigger' }
      steps {
        withCredentials([file(credentialsId: 'kubeconfig', variable: 'KUBECONFIG')]) {
          sh '''
            kubectl -n idea-validator delete job eval --ignore-not-found
            sed "s#idea/evaluation:GITSHA#k3d-registry:5000/idea/evaluation:$TAG#" k8s/eval-job.yaml | kubectl apply -f -
            scripts/check_eval.sh
          '''
        }
      }
    }
  }
  post {
    failure { echo "Pipeline FAILED at tag ${env.TAG}: nothing after the failing stage was deployed." }
    success { echo "Deployed ${env.TAG}" }
  }
}
