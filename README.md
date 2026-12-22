# Cloud Computing Project 1

CET 322   Course Notice Board   Elsewedy University of Technology

Instructors publish notices under their own names. Students read and search announcements. The Flask application uses PostgreSQL for accounts, password hashes, time-based verification and one active session per user per database.

| Stage | Application | Storage |
| --- | --- | --- |
| 1 | Gunicorn behind Nginx on the Linux VM | VM PostgreSQL |
| 2 | Docker web container | PostgreSQL container and volume |
| 3 | Minikube deployment | PostgreSQL pod and PVC |
| 4 | Minikube hybrid deployment | Remote VM PostgreSQL |

Stages 1 and 4 share accounts only when configured for the same database. Docker and the in-cluster deployment have independent data.

## Run

For a new Docker setup, set DB_PASSWORD in your environment and run `docker compose -f stage2-containers/docker-compose.yml up -d --build`. See [account setup and login tests](ACCESS.md). Do not switch an existing standalone container installation to Compose without checking its volume mapping.

For a local test against disposable PostgreSQL use `docker compose -f compose.test.yml up --build --exit-code-from tests`.

### Minikube

Start the minikube profile with the Docker driver. Build course-notice-board:v4 from app and load it into Minikube. For an existing local installation, [Start-Stage3.ps1](Start-Stage3.ps1) handles this deployment from PowerShell using the default namespace. It prompts for the database password only if the Kubernetes Secret is missing. Use the existing PostgreSQL password if a volume already exists. Never delete a PVC to switch stages.

For manual deployment create a Secret named noticeboard-db-secret with the DB_PASSWORD key. Apply stage3-kubernetes/postgres-deployment.yaml, wait for postgres-db, then apply the app deployment and service. Open with `minikube -p minikube service noticeboard-service --url`.

### VM and hybrid

Install the application under /opt/course-notice-board/app with a Python virtual environment in /opt/course-notice-board/venv. Install app/requirements.txt, provision PostgreSQL database noticeboard owned by nb_user, set DB_PASSWORD in /etc/noticeboard.env and restrict access to that file. Adapt the service user and install the supplied systemd and Nginx configurations.

For hybrid, set the VM hostname in the ConfigMap before applying it. Allow only the required database traffic from the cluster. Create a separate noticeboard-hybrid-secret with DB_PASSWORD matching the VM and apply the hybrid manifests. Use `minikube -p minikube service noticeboard-hybrid-service --url`.

This repository contains lab source and deployment templates. Local credentials, database backups, student records and submission documents are excluded.


## Announcement management and demo

Instructors can edit their own course code, title and message or confirm permanent deletion. Students and other instructors cannot change these announcements. Legacy notices without an author ID are read-only.

On Windows, run Show-Containers.cmd to list Docker and Minikube containers, images and status. This reads local runtime data without exposing Docker control to the web server. The VM runs Gunicorn directly.

Rebuild the image after pulling changes. For existing installations use a fresh tag and roll out the web containers only. Keep the existing database and PVC.

## V4 upgrade for the existing lab

1. Pause writes to the VM and Hybrid until the copy and switch finish. On Kali run `bash Upgrade-VM.sh`. It saves the application and database under your home directory and copies noticeboard to noticeboard_hybrid once. Existing copies are preserved. Verify the printed counts. On a new setup create the separate database owned by nb_user first.
2. Allow the existing cluster source to access noticeboard_hybrid in PostgreSQL using the same restricted authentication policy as noticeboard. The two databases share the server and role, with independent records after switching. The copy includes password hashes and authenticator keys. Rotate disclosed credentials in each environment privately.
3. In Windows PowerShell run `.\Upgrade-V4.ps1 -SeparateHybrid` with Docker Desktop and Minikube running. Omit the switch to keep the current Hybrid database. The script targets standalone Docker containers on noticeboard-net, backs up the database, retains the old web container, and replaces the temporary board-release mounts with the image. Check the rollout before resuming writes.
4. Use Show-Containers.cmd to refresh the instructor inventory after changes. It records names, images and states in each reachable app database. Snapshots older than five minutes are flagged. A separate VM database can receive its own snapshot via the record-status CLI using JSON rows of four strings. No runtime control socket is mounted. Counts cover the whole database regardless of search. Active means a session has not expired.

Use `flask --app app rotate-user student01` in the appropriate application environment for each exposed account. This changes the password and setup key and ends the old session. Keep backups private. The readiness endpoint checks PostgreSQL and /live checks the process.
