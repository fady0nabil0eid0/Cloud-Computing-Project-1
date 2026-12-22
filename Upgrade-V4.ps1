param([switch]$SeparateHybrid)
$ErrorActionPreference='Stop'
Set-Location $PSScriptRoot
function Invoke-BoardCommand {
    $cmd=$args[0]
    $params=$args[1..($args.Length-1)]
    & $cmd @params
    if ($LASTEXITCODE -ne 0) {throw "$cmd failed. See previous message."}
}
$k=@('--context','minikube','-n','default')
$image='course-notice-board:v4'
Invoke-BoardCommand docker build -t $image ./app
Invoke-BoardCommand docker start noticeboard-db
Invoke-BoardCommand docker exec noticeboard-db pg_isready -U nb_user -d noticeboard -t 10
$stamp=Get-Date -Format yyyyMMdd-HHmmss
$dump="/tmp/board-$stamp.dump"
Invoke-BoardCommand docker exec noticeboard-db pg_dump -U nb_user -Fc -d noticeboard -f $dump
Invoke-BoardCommand docker exec noticeboard-db pg_restore -l $dump | Out-Null
Invoke-BoardCommand docker cp "noticeboard-db:$dump" "$HOME/board-$stamp.dump"
$web=(Invoke-BoardCommand docker inspect noticeboard-web | ConvertFrom-Json)[0]
if (!$web.NetworkSettings.Networks.'noticeboard-net') {throw 'Unexpected Docker network'}
if ($web.Config.Image -ne $image) {
    $settings=@()
    foreach ($entry in $web.Config.Env) {
        if ($entry -match '^(DB_[A-Z_]+|HTTPS_ONLY)=') {$settings+=@('--env',$entry)}
    }
    $old="noticeboard-web-$stamp"
    $candidate="board-candidate-$stamp"
    Invoke-BoardCommand docker create --name $candidate --network noticeboard-net -p 127.0.0.1:8080:5000 @settings $image
    if ($web.State.Running) {Invoke-BoardCommand docker stop noticeboard-web}
    Invoke-BoardCommand docker rename noticeboard-web $old
    try {
        Invoke-BoardCommand docker start $candidate
        $ready=$false
        for ($i=0;$i -lt 20;$i++) {
            Start-Sleep 1
            try {$ready=(Invoke-RestMethod http://127.0.0.1:8080/health -TimeoutSec 3).version -eq 'v4'} catch {}
            if ($ready) {break}
        }
        if (!$ready) {throw 'Docker health check failed'}
        Invoke-BoardCommand docker rename $candidate noticeboard-web
    } catch {
        docker stop $candidate
        docker rename $old noticeboard-web
        if ($web.State.Running) {docker start noticeboard-web}
        throw
    }
} else {Invoke-BoardCommand docker start noticeboard-web}
Invoke-BoardCommand minikube -p minikube image load $image --overwrite=true
foreach ($app in 'noticeboard-app','noticeboard-hybrid-app') {
    $web=@{name='web';image=$image}
    if ($app -eq 'noticeboard-app') {$web.livenessProbe=@{httpGet=@{path='/live'}}}
    $vol=@{name='board-release';'$patch'='delete'}
    $web.volumeMounts=@(foreach ($file in 'app.py','schema.sql','templates/index.html') {@{mountPath="/app/$file";'$patch'='delete'}})
    $spec=@{containers=@($web);volumes=@($vol)}
    $patch=@{spec=@{template=@{spec=$spec}}}
    $temp=New-TemporaryFile
    try {
        $patch | ConvertTo-Json -Depth 15 | Set-Content $temp.FullName -Encoding ascii
        Invoke-BoardCommand kubectl @k patch deployment $app --patch-file $temp.FullName
    } finally {Remove-Item -LiteralPath $temp.FullName}
    Invoke-BoardCommand kubectl @k rollout status deployment/$app --timeout=180s
}
if ($SeparateHybrid) {
    $app='noticeboard-hybrid-app'
    $check="import os,psycopg2;e=os.environ;c=psycopg2.connect(host=e['DB_HOST'],port=e.get('DB_PORT','5432'),user=e['DB_USER'],password=e['DB_PASSWORD'],dbname='noticeboard_hybrid',connect_timeout=5);cur=c.cursor();cur.execute('SELECT current_database(),count(*) FROM users');print(cur.fetchone());c.close()"
    Invoke-BoardCommand kubectl @k exec deployment/$app -- python -c $check
    $temp=New-TemporaryFile
    try {
        '{"data":{"DB_NAME":"noticeboard_hybrid"}}' | Set-Content $temp.FullName -Encoding ascii
        Invoke-BoardCommand kubectl @k patch configmap hybrid-db-config --patch-file $temp.FullName
        Invoke-BoardCommand kubectl @k rollout restart deployment/$app
        Invoke-BoardCommand kubectl @k rollout status deployment/$app --timeout=180s
    } finally {Remove-Item -LiteralPath $temp.FullName}
}
& "$PSScriptRoot/Collect-Status.ps1"
Invoke-BoardCommand kubectl @k get deploy
Invoke-RestMethod http://127.0.0.1:8080/health
