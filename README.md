# Cloud-Based Student Assignment Submission System
**One project for two subjects: Cloud Computing + DevOps (5th Sem, SNPSU)**

Teachers publish assignments with deadlines. Students upload files from anywhere. Teachers download,
grade and give feedback. Late submissions are flagged automatically. Grades export to CSV.

> **Title note (DevOps list):** this exact title is not in the 30-title list. Closest matches are
> #7 *Online Examination and Quiz Portal*, #3 *Student Attendance Management* and #15 *Student Feedback
> Collection*. They all use the same stack (Flask + MySQL + Docker + GitHub Actions) as this project.
> **Get your DevOps faculty to approve this title (or map it to #7) before you demo.**

## Tech stack (matches the DevOps "Common Requirements" table)
| DevOps activity | Tool used here | Where to see it |
|---|---|---|
| Source code management | Git + GitHub | commit history, branches, pull requests |
| Application | Python Flask, HTML, CSS | `app/` |
| Database | MySQL 8 (SQLite only for tests) | `schema_mysql.sql`, `docker-compose.yml` |
| CI / CD | GitHub Actions (+ `Jenkinsfile` alternative) | `.github/workflows/ci-cd.yml` |
| Containerisation | Docker + Docker Compose | `Dockerfile`, `docker-compose.yml` |
| Deployment | AWS EC2 (+ S3 for files) | section "Deploy to AWS" |
| Documentation | this README | |

## Architecture
```
Browser --HTTPS--> AWS EC2 (Docker host)
                     |-- container: Flask + gunicorn  --(boto3, IAM role)--> AWS S3 (private bucket, files)
                     '-- container: MySQL 8 (volume)   [or AWS RDS in production]
GitHub push -> GitHub Actions: lint -> test -> docker build -> smoke test -> push to GHCR -> SSH deploy to EC2
```

## Run locally (no Docker, fastest)
```bash
pip install -r requirements.txt
TEACHER_CODE=teacher123 flask --app wsgi run      # uses SQLite + local folder
python -m unittest -v                              # 13 automated tests
```
Open http://127.0.0.1:5000. Sign up as a student, or enter the teacher code on the sign-up page to become a teacher.

## Run with Docker (what you demo)
```bash
cp .env.example .env        # edit the passwords and TEACHER_CODE
docker compose up --build   # Flask + MySQL, open http://localhost
```

## CI/CD pipeline (GitHub Actions)
1. **test** job: flake8 lint + unit tests on every push and pull request.
2. **docker** job: builds the image (tagged with the commit SHA), starts it and calls `/health`; on `main` pushes it to GitHub Container Registry.
3. **deploy** job (main only): SSH into the EC2 server, `git pull`, `docker compose up -d --build`, then checks `/health`.
   Add repo secrets `EC2_HOST`, `EC2_USER`, `EC2_SSH_KEY` to enable it. Without them the job skips safely.

The footer of every page and `/health` show the deployed commit SHA, so you can prove which version is live.

## Deploy to AWS (free tier)
1. EC2: launch Ubuntu `t2.micro` / `t3.micro`. Security group: allow 22 (your IP only) and 80.
2. Install Docker: `sudo apt update && sudo apt install -y docker.io docker-compose-v2 git && sudo usermod -aG docker ubuntu` (log out and in).
3. `git clone <your repo> ~/assignment-portal && cd ~/assignment-portal && cp .env.example .env` and edit `.env`.
4. `docker compose up -d --build`. Open `http://<EC2 public IP>`.
5. **Use S3 for files (the cloud part):**
   - Create a bucket with *Block all public access* ON.
   - Create an IAM role for EC2 with a policy allowing only `s3:PutObject`, `s3:GetObject`, `s3:DeleteObject` on `arn:aws:s3:::YOUR_BUCKET/*`. Attach it to the instance. **No access keys are stored anywhere.**
   - EC2 > Instance > Modify instance metadata options: set *Metadata response hop limit* to **2** (so the container can read the role).
   - In `.env` set `STORAGE_BACKEND=s3`, `S3_BUCKET=YOUR_BUCKET`, `AWS_REGION=ap-south-1`, then `docker compose up -d`.
   - Downloads now use **pre-signed URLs that expire in 60 seconds**.
6. Optional: swap the MySQL container for AWS RDS by changing `DATABASE_URL`.
7. Add the GitHub secrets from the CI/CD section so every push auto-deploys.

## Security features
Passwords hashed (Werkzeug), CSRF tokens on all forms, role checks on every teacher route, students can only
download their own files, upload type and 10 MB limit, filename sanitising, parameterised SQL (no injection),
non-root container, secrets only in environment variables, private S3 bucket.

## Cloud Computing concepts to cover in the report
- **Service models:** EC2 = IaaS (we manage OS + Docker), S3 = object storage service, RDS (optional) = PaaS, our deployed site = SaaS for students and teachers.
- **Object storage vs database:** files in S3, metadata (who/when/grade) in MySQL.
- **IAM and least privilege:** the EC2 role can only touch one bucket. Private bucket, 60 s signed URLs.
- **Scalability and availability:** run more containers behind a load balancer; S3 and RDS scale and replicate on their own. Our app is stateless (state in DB and S3), which makes this possible.
- **Cost model:** pay-as-you-go, free tier here. Compare EC2 + S3 + RDS vs a managed platform like Render/Supabase.
- **Shared responsibility:** AWS secures hardware and the data centre; we secure the OS, security group, IAM policy, app code and data.
- **Deployment models:** public cloud (AWS). Mention hybrid/private for contrast.

## DevOps concepts to cover in the report
- **Version control workflow:** feature branches, pull requests, meaningful commits (each team member should commit).
- **CI:** automated lint + tests on every push so broken code never reaches `main`.
- **CD:** automatic deployment after tests pass (SSH + Compose). Mention rollback by redeploying an older SHA tag from GHCR.
- **Containers:** same image runs on a laptop, in CI and on EC2 ("works on my machine" solved). Image layers, `.dockerignore`, non-root user, `HEALTHCHECK`.
- **Infrastructure as Code:** `docker-compose.yml` describes the whole stack.
- **Monitoring basics:** `/health` endpoint, `docker logs`, `docker compose ps`.
- **Jenkins:** `Jenkinsfile` has the same stages, for comparison with GitHub Actions.

## Demo script (about 5 minutes)
1. Show GitHub: commits by all members, the Actions tab with a green run.
2. Make a tiny change (e.g. footer text), push, watch the pipeline run and deploy.
3. Open the live URL. Teacher creates an assignment with a deadline.
4. Student signs up, uploads a file; show "late" by using a past deadline.
5. Teacher downloads, grades, exports CSV. Student sees the grade.
6. Show AWS: file in the S3 bucket (private), IAM role, EC2 instance. Show `docker compose ps` and `/health`.
7. Break a test on purpose in a branch to show the pipeline failing and blocking the merge.

## Suggested team split (5 members)
Backend routes and DB; Frontend templates and CSS; Docker and Compose; CI/CD pipeline; AWS setup, tests and documentation.
(Everyone commits to GitHub so the history shows collaboration.)

## Known limitations (say these honestly in the viva)
- Deadline is not enforced: late work is accepted but flagged.
- No email notifications, courses or groups, or plagiarism check.
- Single EC2 server, so no high availability until a load balancer and RDS are added.
- HTTP only in the basic setup. For real use add HTTPS (Nginx + Let's Encrypt, or an ALB with ACM).
- Students cannot replace a file after it is graded.

## Likely viva questions
- *Why S3 instead of saving files on the server?* Server disks are lost when instances are replaced, do not scale, and cost more. S3 is durable, cheap and independent of the app.
- *Why a pre-signed URL?* It gives temporary access to a private file without making the bucket public or proxying the bytes through our server.
- *What happens on `git push`?* Lint, test, build image, smoke test, push to registry, SSH deploy, health check.
- *Why Docker?* Same environment everywhere, fast rollback, one command to start the full stack.
- *Why no AWS keys in the code?* The EC2 IAM role provides short-lived credentials automatically. Keys in Git are a major security risk.
- *How would you scale this?* Stateless containers behind an ALB with auto scaling, RDS Multi-AZ, S3 for files.
- *Difference between CI, CD and Continuous Delivery?* CI = integrate and test automatically; Delivery = always releasable; Deployment = released automatically.

## Report outline
1. Introduction and problem statement  2. Objectives  3. Architecture diagram  4. Tech stack and why
5. Cloud concepts mapping  6. DevOps pipeline (screenshots of Actions, Docker, EC2, S3)  7. Database design
8. Security  9. Testing  10. Results and screenshots  11. Limitations and future work
(Future work: SES email notifications, Lambda deadline reminders, Terraform for the AWS setup, HTTPS, load balancer.)
