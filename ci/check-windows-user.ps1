# Integration test for an ephemeral GitHub-hosted Windows runner.
param([switch]$Child, [string]$Directory, [string]$Archive, [string]$MarketArchive, [string]$Photo)
$ErrorActionPreference = 'Stop'

if ($Child) {
    # Use only the programs a standard Windows account has after installing WorkBuddy.
    $env:PATH = "$env:SystemRoot\System32;$env:SystemRoot"
    $env:PSModulePath = (Join-Path $PSHOME 'Modules')
    foreach ($name in 'PHOTOBOOK_ENGINE','PHOTOBOOK_ALLOW_LOCAL_RELEASE','PYTHONPATH','PYTHONHOME') {
        Remove-Item "Env:$name" -ErrorAction SilentlyContinue
    }
    $who = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
    if ($who.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { throw 'Expected a standard user' }
    if (Get-Command python -ErrorAction SilentlyContinue) { throw 'Developer Python on test PATH' }
    $env:PHOTOBOOK_CACHE = Join-Path $Directory '全新 缓存'
    $skill = Join-Path $Directory '技能'
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    [IO.Compression.ZipFile]::ExtractToDirectory((Join-Path $Directory 'workbuddy.zip'), $skill)
    $launcher = Join-Path $skill 'travel-photobook/scripts/photobook.ps1'
    $source = Join-Path $Directory '测试照片'
    $probe = & $launcher doctor --probe-image (Join-Path $source '旅行.heic') | Out-String | ConvertFrom-Json
    if ($LASTEXITCODE -ne 0 -or $probe.state -ne 'READY' -or !$probe.model_probe.normalised -or $probe.model_probe.model -ne 'clip-vit-b32-visual-int8-v1') { throw 'Model probe failed' }
    $job = & $launcher start $source --output (Join-Path $Directory '成品') --work-root (Join-Path $Directory '任务') | Out-String | ConvertFrom-Json
    if ($LASTEXITCODE -ne 0 -or !$job.job) { throw 'Could not start job' }
    $scan = & $launcher advance $job.job | Out-String | ConvertFrom-Json
    if ($LASTEXITCODE -ne 0 -or $scan.stage -ne 'scan') { throw 'Could not scan photos' }
    # A second run with an unreachable engine URL can only succeed from the verified cache.
    $market = Join-Path $Directory '市场包'
    [IO.Compression.ZipFile]::ExtractToDirectory((Join-Path $Directory 'market.zip'), $market)
    [IO.File]::WriteAllText((Join-Path $market 'scripts/runtime-windows-x64.url'), 'https://127.0.0.1:1/unavailable')
    $warm = & (Join-Path $market 'scripts/photobook.ps1') doctor | Out-String | ConvertFrom-Json
    if ($LASTEXITCODE -ne 0 -or $warm.state -ne 'READY' -or !$warm.model.cached) { throw 'Warm start failed' }
    [pscustomobject]@{system=[Environment]::OSVersion.VersionString; platform=$probe.platform;
        administrator=$false; model=$probe.model_probe; scan=$scan.stage; warm_cache=$true;
        workbuddy_desktop=$false} | ConvertTo-Json -Depth 4
    exit 0
}

if ($env:GITHUB_ACTIONS -ne 'true' -or $env:PHOTOBOOK_RUNNER_TYPE -ne 'github-hosted') {
    throw 'Standard-user provisioning is restricted to a disposable hosted CI runner'
}
$id = [guid]::NewGuid().ToString('N')
$name = 'pbtest' + $id.Substring(0,8)
$password = ConvertTo-SecureString ($id + 'aA1!') -AsPlainText -Force
$user = New-LocalUser -Name $name -Password $password
$stage = Join-Path $env:PUBLIC $name
try {
    New-Item -ItemType Directory -Path $stage | Out-Null
    $source = New-Item -ItemType Directory -Path (Join-Path $stage '测试照片')
    Copy-Item -LiteralPath $PSCommandPath -Destination (Join-Path $stage 'check.ps1')
    Copy-Item -LiteralPath $Archive -Destination (Join-Path $stage 'workbuddy.zip')
    Copy-Item -LiteralPath $MarketArchive -Destination (Join-Path $stage 'market.zip')
    Copy-Item -LiteralPath $Photo -Destination (Join-Path $source.FullName '旅行.heic')
    & icacls $stage /grant ("*" + $user.SID.Value + ':(OI)(CI)M') | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Could not grant access to the isolated test folder' }
    $credential = New-Object Management.Automation.PSCredential("$env:COMPUTERNAME\$name",$password)
    $shell = "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe"
    $out = Join-Path $stage 'result.json'
    $err = Join-Path $stage 'stderr.txt'
    $proc = Start-Process $shell -Credential $credential -LoadUserProfile -WorkingDirectory $stage -Wait -PassThru `
        -ArgumentList "-NoProfile -NonInteractive -File `"$stage\check.ps1`" -Child -Directory `"$stage`"" `
        -RedirectStandardOutput $out -RedirectStandardError $err
    if ($proc.ExitCode -ne 0) { throw ([IO.File]::ReadAllText($err) + [IO.File]::ReadAllText($out)) }
    $record = Get-Content -Raw $out | ConvertFrom-Json
    if (!$record.warm_cache -or $record.administrator -ne $false) { throw 'Incomplete standard-user result' }
    Copy-Item $out 'windows-standard-user.json'
    Get-Content $out
}
finally {
    Remove-LocalUser -Name $name
    if (Test-Path $stage) { Remove-Item -Recurse -Force $stage }
}
