// Jenkins alternative to GitHub Actions (same stages). Needs Docker + Python on the agent.
pipeline {
  agent any
  environment { IMAGE = "assignment-portal:${env.BUILD_NUMBER}" }
  stages {
    stage('Checkout')  { steps { checkout scm } }
    stage('Install')   { steps { sh 'python3 -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt' } }
    stage('Test')      { steps { sh '. .venv/bin/activate && python -m unittest -v' } }
    stage('Build')     { steps { sh 'docker build --build-arg APP_VERSION=${BUILD_NUMBER} -t $IMAGE .' } }
    stage('Smoke test') {
      steps {
        sh '''docker rm -f smoke || true
              docker run -d --name smoke -p 8000:8000 $IMAGE
              sleep 10 && curl -fs http://localhost:8000/health
              docker rm -f smoke'''
      }
    }
    stage('Deploy') {
      when { branch 'main' }
      steps { sh 'APP_VERSION=${BUILD_NUMBER} docker compose up -d --build' }
    }
  }
}
