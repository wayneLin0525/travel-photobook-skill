# Windows-native bootstrap. No Python, Node, Git, or administrator account required.
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
$env:PSModulePath = (Join-Path $PSHOME 'Modules') + [IO.Path]::PathSeparator + $env:PSModulePath
$engineArguments = $args
if ($env:PHOTOBOOK_ENGINE) { & $env:PHOTOBOOK_ENGINE @engineArguments; exit $LASTEXITCODE }
$skillDir = Split-Path -Parent $PSScriptRoot
$build = [Microsoft.Win32.Registry]::GetValue('HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Windows NT\CurrentVersion', 'CurrentBuildNumber', $null)
if ($null -ne $build -and [int]$build -lt 10240) { throw "WorkBuddy 需要 Windows 10 或更高版本，检测到系统构建 $build。" }
$arch = [System.Runtime.InteropServices.RuntimeInformation]::OSArchitecture.ToString().ToLower()
if ($arch -eq 'x64') { $platform = 'windows-x64' }
elseif ($arch -eq 'arm64') { $platform = 'windows-arm64' }
else { throw '尚未发布此Windows架构的运行包。' }
$cache = if ($env:PHOTOBOOK_CACHE) { $env:PHOTOBOOK_CACHE } else { Join-Path $env:LOCALAPPDATA 'travel-photobook' }
$manifest = Join-Path $skillDir "assets/runtime/$platform"
if (!(Test-Path "$manifest.url") -and !(Test-Path "$manifest.sha256")) {
    $manifest = Join-Path $PSScriptRoot "runtime-$platform"
}
if (!(Test-Path "$manifest.url") -or !(Test-Path "$manifest.sha256")) { throw "尚未配置已发布运行包：$platform。请查看此平台的支持状态。" }
$url = (Get-Content "$manifest.url" -Raw).Trim()
$expected = (Get-Content "$manifest.sha256" -Raw).Trim()
if ($expected -notmatch '^[0-9a-f]{64}$') { throw '运行包校验值无效。' }
$localRelease = $url.StartsWith('file://') -and $env:PHOTOBOOK_ALLOW_LOCAL_RELEASE -eq '1'
if (!$url.StartsWith('https://') -and !$localRelease) { throw '运行包地址必须是HTTPS。' }
$parent = Join-Path $cache 'runtime/0.3.0'
$target = Join-Path $parent "$platform-$expected"
$engine = Join-Path $target 'photobook-engine/photobook-engine.exe'
if (!(Test-Path $engine) -or !(Test-Path (Join-Path $target '.ready'))) {
    New-Item -ItemType Directory -Force $parent | Out-Null
    $staging = Join-Path $parent ('.install-' + [guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory $staging | Out-Null
    try {
        $archive = Join-Path $staging 'runtime.zip'
        if ($localRelease) { Copy-Item ([uri]$url).LocalPath $archive }
        else {
            [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
            $downloaded = $false
            for ($i=0; $i -lt 3; $i++) {
                try {
                    $client = New-Object System.Net.WebClient
                    try { $client.DownloadFile([uri]$url, $archive) } finally { $client.Dispose() }
                    $downloaded=$true
                    break
                }
                catch { if ($i -eq 2) { throw } }
            }
            if (!$downloaded) { throw '自动下载运行包失败。' }
        }
        $digest = [Security.Cryptography.SHA256]::Create()
        try {
            $stream = [IO.File]::OpenRead($archive)
            try { $hash = $digest.ComputeHash($stream) } finally { $stream.Dispose() }
        } finally { $digest.Dispose() }
        $actual = [BitConverter]::ToString($hash).Replace('-', '').ToLowerInvariant()
        if ($actual -ne $expected) { throw '运行包SHA-256校验失败。' }
        $unpacked = Join-Path $staging 'unpacked'
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        [IO.Compression.ZipFile]::ExtractToDirectory($archive, $unpacked)
        if (!(Test-Path (Join-Path $unpacked 'photobook-engine/photobook-engine.exe'))) { throw '运行包缺少入口。' }
        Set-Content -Path (Join-Path $unpacked '.ready') -Value $expected
        if (!(Test-Path $target)) {
            try { [System.IO.Directory]::Move($unpacked,$target) }
            catch { if (!(Test-Path (Join-Path $target '.ready'))) { throw } }
        }
        elseif (!(Test-Path (Join-Path $target '.ready'))) { throw '现有运行包不完整。' }
    } finally { Remove-Item -Recurse -Force $staging }
}
& $engine @engineArguments
exit $LASTEXITCODE
