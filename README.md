# Cloud Computing Project 1

CET 322   Course Notice Board   Elsewedy University of Technology

Instructors publish notices under their own names. Students read and search announcements. The Flask application uses PostgreSQL for accounts, password hashes, time-based verification and one active session per user per database.

| Stage | Application | Storage |
| --- | --- | --- |
| 1 | Gunicorn behind Nginx on Ubuntu | VM PostgreSQL |
| 2 | Docker web container | PostgreSQL container and volume |
| 3 | Minikube deployment | PostgreSQL pod and PVC |
| 4 | Minikube hybrid deployment | Remote VM PostgreSQL |

Stages 1 and 4 share accounts only when configured for the same database. Docker and the in-cluster deployment have independent data.

## Run

For a new Docker setup, set DB_PASSWORD in your environment and run `docker compose -f stage2-containers/docker-compose.yml up -d --build`. See [account setup and login tests](ACCESS.md). Do not switch an existing standalone container installation to Compose without checking its volume mapping.

For a local test against disposable PostgreSQL use `docker compose -f compose.test.yml up --build --exit-code-from tests`.

### Minikube

Start the minikube profile with the Docker driver. Build course-notice-board:v3 from app and load it into Minikube. For an existing local installation, [Start-Stage3.ps1](Start-Stage3.ps1) handles this deployment from PowerShell using the default namespace. It prompts for the database password only if the Kubernetes Secret is missing. Use the existing PostgreSQL password if a volume already exists. Never delete a PVC to switch stages.

For manual deployment create a Secret named noticeboard-db-secret with the DB_PASSWORD key. Apply stage3-kubernetes/postgres-deployment.yaml, wait for postgres-db, then apply the app deployment and service. Open with `minikube -p minikube service noticeboard-service --url`.

### VM and hybrid

Install the application under /opt/course-notice-board/app with a Python virtual environment in /opt/course-notice-board/venv. Install app/requirements.txt, provision PostgreSQL database noticeboard owned by nb_user, set DB_PASSWORD in /etc/noticeboard.env and restrict access to that file. Adapt the service user and install the supplied systemd and Nginx configurations.

For hybrid, set the VM hostname in the ConfigMap before applying it. Allow only the required database traffic from the cluster. Create a separate noticeboard-hybrid-secret with DB_PASSWORD matching the VM and apply the hybrid manifests. Use `minikube -p minikube service noticeboard-hybrid-service --url`.

This repository contains lab source and deployment templates. Local credentials, database backups, student records and submission documents are excluded.


## Announcement management and demo

Instructors can edit their own course code, title and message or confirm permanent deletion. Students and other instructors cannot change these announcements. Legacy notices without an author ID are read-only.

On Windows, run Show-Containers.cmd to list Docker and Minikube containers, images and status. This reads local runtime data without exposing Docker control to the web server. The VM runs Gunicorn directly.

Rebuild the image after pulling changes. For existing installations use a fresh tag and roll out the web containers only. Keep the existing database and PVC.
