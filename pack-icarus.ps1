param([Parameter(Mandatory=$true)][string]$Ucrt64)

$ErrorActionPreference = 'Stop'
$source = (Resolve-Path -LiteralPath $Ucrt64).Path
$destination = Join-Path $PSScriptRoot '.build/icarus-runtime'
foreach ($file in 'bin/iverilog.exe','bin/vvp.exe','lib/ivl/ivl.exe','share/licenses') {
    if (-not (Test-Path -LiteralPath (Join-Path $source $file))) {
        throw "The MSYS2 UCRT64 installation is missing $file."
    }
}
New-Item -ItemType Directory -Path $destination -Force | Out-Null
$bin = New-Item -ItemType Directory -Path (Join-Path $destination 'bin') -Force
$lib = New-Item -ItemType Directory -Path (Join-Path $destination 'lib') -Force
$share = New-Item -ItemType Directory -Path (Join-Path $destination 'share') -Force
foreach ($executable in 'iverilog.exe','vvp.exe') {
    Copy-Item -LiteralPath (Join-Path $source "bin/$executable") -Destination $bin.FullName -Force
}
$runtimeDlls = 'libbz2-1.dll','libgcc_s_seh-1.dll','libhistory8.dll','libncursesw6.dll',
    'libreadline8.dll','libstdc++-6.dll','libtermcap-0.dll','libwinpthread-1.dll','zlib1.dll','libz-1.dll'
foreach ($name in $runtimeDlls) {
    $dll = Join-Path $source "bin/$name"
    if (Test-Path -LiteralPath $dll) {
        Copy-Item -LiteralPath $dll -Destination $bin.FullName -Force
    }
}
Copy-Item -LiteralPath (Join-Path $source 'lib/ivl') -Destination $lib.FullName -Recurse -Force
Copy-Item -LiteralPath (Join-Path $source 'share/licenses') -Destination $share.FullName -Recurse -Force
Write-Output "Staged Icarus runtime at $destination"
