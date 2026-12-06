FROM jenkins/jenkins:lts-jdk17
USER root
RUN apt-get update && apt-get install -y --no-install-recommends docker-cli python3 python3-venv python3-pip curl ca-certificates git \
 && curl -fsSLo /usr/local/bin/kubectl https://dl.k8s.io/release/v1.31.4/bin/linux/$(dpkg --print-architecture)/kubectl \
 && chmod +x /usr/local/bin/kubectl && rm -rf /var/lib/apt/lists/* \
 && git config --system --add safe.directory '*'
# root so the mounted docker socket is usable (local demo only)
ENV JAVA_OPTS="-Djenkins.install.runSetupWizard=false -Dhudson.plugins.git.GitSCM.ALLOW_LOCAL_CHECKOUT=true" CASC_JENKINS_CONFIG=/casc/jenkins.yaml
RUN jenkins-plugin-cli --plugins workflow-aggregator git credentials-binding configuration-as-code pipeline-stage-view timestamper job-dsl
COPY casc.yaml /casc/jenkins.yaml
