$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$taskRoot = Split-Path -Parent $PSScriptRoot
$taskTools = Join-Path $taskRoot '.tools'
$taskLock = Get-Content -Raw -LiteralPath (Join-Path $PSScriptRoot 'toolchain.json') | ConvertFrom-Json
New-Item -ItemType Directory -Force -Path $taskTools | Out-Null

$spec = $taskLock.blastem
$archive = Join-Path $taskTools 'blastem.zip'
if (!(Test-Path -LiteralPath $archive)) {
    & curl.exe -L --fail --max-time 120 $spec.url -o $archive
    if ($LASTEXITCODE -ne 0) { throw "Download failed for blastem" }
}
$hash = (Get-FileHash -Algorithm SHA256 -LiteralPath $archive).Hash.ToLowerInvariant()
if ($hash -ne $spec.sha256) {
    throw "Checksum mismatch for blastem ($hash != $($spec.sha256)). No files extracted."
}
$dest = Join-Path $taskTools $spec.folder
Expand-Archive -LiteralPath $archive -DestinationPath $dest -Force
Write-Output ("Ready: blastem " + $spec.version)
