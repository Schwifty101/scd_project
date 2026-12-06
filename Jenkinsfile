pipeline {
  agent any
  options { timestamps() }
  parameters {
    booleanParam(name: 'DEPLOY', defaultValue: true, description: 'Deploy to the k3d cluster after build+push')
    booleanParam(name: 'FORCE_FAIL', defaultValue: false, description: 'Fail the test stage on purpose (demo of a red run)')
  }
  triggers { pollSCM('H/2 * * * *'); cron('H 2 * * *') }
  environment {
    PIP_DISABLE_PIP_VERSION_CHECK = '1'
  }
  stages {
    stage('Checkout') {
      steps { checkout scm
        script { env.TAG = sh(returnStdout: true, script: 'git rev-parse --short=7 HEAD').trim() } }
    }
    stage('Test') {
      steps {
        script { if (params.FORCE_FAIL) { error('FORCE_FAIL=true: failing the test stage on purpose') } }
        // fast subset: lint + verdict and common unit tests (venv cached in JENKINS_HOME)
        sh '''
          V=$JENKINS_HOME/ci-venv; [ -d $V ] || python3 -m venv $V
          . $V/bin/activate
          pip install -q pytest==8.3.4 pytest-asyncio==0.25.0 respx==0.22.0 ruff==0.8.4 ./common \
            -r services/verdict/requirements.txt -r services/gateway/requirements.txt
          ruff check common services/verdict/src services/gateway/src
          (cd services/verdict && PYTHONPATH=. python -m pytest -q -x)
          python -m pytest -q -x common/tests   # gateway tests need embedded postgres (refuses to run as root) -> run in GitHub Actions
        '''
      }
    }
    stage('Build and push') {
      steps { sh 'scripts/build_push_images.sh $TAG' }   // tags by short commit SHA, pushes to localhost:5001
    }
    stage('Deploy to test cluster') {
      when { expression { params.DEPLOY } }
      steps {
        withCredentials([file(credentialsId: 'kubeconfig', variable: 'KUBECONFIG')]) {
          sh 'scripts/deploy.sh $TAG'
        }
      }
    }
    stage('Smoke test') {
      when { expression { params.DEPLOY } }
      steps {
        withCredentials([file(credentialsId: 'kubeconfig', variable: 'KUBECONFIG')]) {
          sh 'scripts/smoke_test.sh'
        }
      }
    }
    stage('Nightly evaluation') {
      when { allOf { triggeredBy 'TimerTrigger'; expression { params.DEPLOY } } }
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
    success { echo "Pipeline OK for ${env.TAG} (deploy=${params.DEPLOY})" }
  }
}
