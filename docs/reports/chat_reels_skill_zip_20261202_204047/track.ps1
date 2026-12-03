param([Parameter(Mandatory)] [string] $Title,[Parameter(Mandatory)] [string] $Description,[Parameter(Mandatory)] [string] $Evidence,[Parameter(Mandatory)] [string] $Label,[string]$State='in_progress')
$ErrorActionPreference='Stop'
$cfgText=[IO.File]::ReadAllText((Join-Path $env:USERPROFILE '.codex/AGENTS.md'))
$headerSecret=[regex]::Match($cfgText,'(?i)X-AI-Token:\s*([A-Za-z0-9_-]{10,})').Groups[1].Value
if(!$headerSecret){throw 'Tracker credentials missing'}
$headers=@{'X-AI-Token'=$headerSecret}
$base='https://todo.namnan.co.th/api/activities'
$start=Get-Content -LiteralPath (Join-Path $PSScriptRoot 'logs/tracker-start.json') -Raw | ConvertFrom-Json
$old=(Invoke-RestMethod -Uri "$base/$($start.id)" -Headers $headers).item
$projectName=Split-Path -Leaf (git rev-parse --show-toplevel)
if($old.project -ne $projectName){throw 'Tracker project mismatch'}
$row=[ordered]@{actor='ai-full-dev-bot';owner='ai-full-dev-bot';status=$State;priority='high';due_date=(Get-Date -Format 'yyyy-MM-dd');project=$projectName;site=$old.site;machine_name=$old.machine_name;evidence=$Evidence;title=$Title;description=$Description}
$encoded=[Text.Encoding]::UTF8.GetBytes(($row|ConvertTo-Json -Compress))
$result=Invoke-RestMethod -Uri $base -Method Post -Headers $headers -ContentType 'application/json; charset=utf-8' -Body $encoded
$itemId=if($result.id){$result.id}else{$result.item.id}
if(!$itemId){throw 'Missing activity id'}
$stored=(Invoke-RestMethod -Uri "$base/$itemId" -Headers $headers).item
[ordered]@{id=$itemId;project=$stored.project;status=$stored.status;evidence=$Evidence} | ConvertTo-Json | Tee-Object -FilePath (Join-Path $PSScriptRoot "logs/tracker-$Label.json")
if($State -in 'done','blocked'){
    $statusBody=[Text.Encoding]::UTF8.GetBytes(($row | ConvertTo-Json -Compress))
    foreach($file in Get-ChildItem -Path (Join-Path $PSScriptRoot 'logs/tracker-*.json')){
        $a=Get-Content -Raw -LiteralPath $file.FullName | ConvertFrom-Json
        $oldId=if($a.start){$a.start}elseif($a.progress){$a.progress}else{$a.id}
        if($oldId -and $oldId -ne $itemId){$null=Invoke-RestMethod -Uri "$base/$oldId/status" -Method Patch -Headers $headers -ContentType 'application/json; charset=utf-8' -Body $statusBody}
    }
}
