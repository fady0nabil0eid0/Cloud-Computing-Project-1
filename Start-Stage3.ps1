$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
function Run-Checked {
    $exe = $args[0]
    $params = $args[1..($args.Length-1)]
    & $exe @params
    if ($LASTEXITCODE -ne 0) { throw "$exe failed. See the output above." }
}
$k = @('--context','minikube','--namespace','default')
Run-Checked minikube -p minikube start --driver=docker
Run-Checked docker build -t course-notice-board:v3 ./app
Run-Checked minikube -p minikube image load course-notice-board:v3 --overwrite=true
$secret = Run-Checked kubectl @k get secret noticeboard-db-secret --ignore-not-found -o name
if (!$secret) {
    $pw = Read-Host 'Stage 3 DB password (existing password for an existing volume, otherwise choose a new one)' -AsSecureString
    if (!$pw.Length) {throw 'A password is required'}
    $value = [Net.NetworkCredential]::new('', $pw).Password
    $key = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($value))
    $obj = @{apiVersion='v1';kind='Secret';metadata=@{name='noticeboard-db-secret'};data=@{DB_PASSWORD=$key}}
    $obj | ConvertTo-Json -Depth 4 | kubectl @k create -f -
    if ($LASTEXITCODE -ne 0) { throw 'Could not create database secret' }
    Remove-Variable obj,key,value,pw
}
Run-Checked kubectl @k apply -f stage3-kubernetes/postgres-deployment.yaml
Run-Checked kubectl @k rollout status deployment/postgres-db --timeout=150s
Run-Checked kubectl @k apply -f stage3-kubernetes/app-deployment.yaml
Run-Checked kubectl @k apply -f stage3-kubernetes/app-service.yaml
Run-Checked kubectl @k rollout restart deployment/noticeboard-app
Run-Checked kubectl @k rollout status deployment/noticeboard-app --timeout=180s
Run-Checked kubectl @k get deploy,svc,pvc
Run-Checked kubectl @k exec deployment/noticeboard-app '--' python -c "import urllib.request; assert b'Authenticator code' in urllib.request.urlopen('http://localhost:5000/').read(); print('Login page OK')"
foreach ($role in 'instructor','student') {
    $username = Read-Host "$role username (Enter to skip)"
    if ($username) {
        $name = Read-Host 'Display name'
        Run-Checked kubectl @k exec -it deployment/noticeboard-app '--' flask --app app create-user $role $username $name
        Read-Host 'Save the private setup key in your authenticator and press Enter' | Out-Null
    }
}
Run-Checked minikube -p minikube service noticeboard-service --url
