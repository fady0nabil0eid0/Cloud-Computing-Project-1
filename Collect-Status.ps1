param([switch]$KubeOnly)
$ErrorActionPreference='Stop'
$k=@('--context','minikube','-n','default','--request-timeout=12s')
$rows=New-Object Collections.ArrayList
$dockerReady=$false
if (!$KubeOnly -and (Get-Command docker -ErrorAction SilentlyContinue)) {
    $items=docker ps -a --filter "name=noticeboard-" --format '{{json .}}'
    if ($LASTEXITCODE -eq 0) {
        $dockerReady=$true
        foreach ($item in $items) {
            $d=$item | ConvertFrom-Json
            [void]$rows.Add(@('Docker',$d.Names,$d.Image,$d.Status))
        }
    }
}
if (!$dockerReady) { [void]$rows.Add(@('Docker','Windows host','-','Not collected')) }
$targets=@()
if (Get-Command kubectl -ErrorAction SilentlyContinue) {
    $pods=kubectl @k get pods -l 'app in (noticeboard-app,postgres-db,noticeboard-hybrid)' -o json
    if ($LASTEXITCODE -eq 0) {
        foreach ($p in ($pods | ConvertFrom-Json).items) {
            foreach ($c in $p.status.containerStatuses) {
                $s="$($p.status.phase) / Ready $($c.ready) / Restarts $($c.restartCount)"
                [void]$rows.Add(@('Minikube',"$($p.metadata.name)/$($c.name)",$c.image,$s))
            }
        }
        $targets=@('noticeboard-app','noticeboard-hybrid-app')
    }
}
if (!$targets) {[void]$rows.Add(@('Minikube','Cluster','-','Not collected'))}
$rows | ForEach-Object { Write-Host ($_ -join '  ') }
$json=ConvertTo-Json -InputObject $rows -Compress -Depth 5
foreach ($app in $targets) {
    $json | kubectl @k exec -i deployment/$app -- flask --app app record-status
    if ($LASTEXITCODE) { Write-Warning "Snapshot failed for $app" }
}
if ($dockerReady) {
    $json | docker exec -i noticeboard-web flask --app app record-status
    if ($LASTEXITCODE) { Write-Warning 'Docker snapshot failed' }
}
