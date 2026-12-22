@echo off
echo Docker - application and database
docker ps -a --filter "name=noticeboard-" --format "table {{.Names}}\t{{.Image}}\t{{.Status}}\t{{.Ports}}"
echo.
echo Minikube - application, database and hybrid containers
kubectl --context minikube -n default --request-timeout=8s get pods -l "app in (noticeboard-app,postgres-db,noticeboard-hybrid)" -o "custom-columns=POD:.metadata.name,CONTAINER:.spec.containers[*].name,IMAGE:.spec.containers[*].image,READY:.status.containerStatuses[*].ready,STATE:.status.phase,RESTARTS:.status.containerStatuses[*].restartCount"
pause
