param([string]$Python = "python", [string]$IcarusRoot = $env:CB_ICARUS_ROOT)

$ErrorActionPreference = 'Stop'
$project = $PSScriptRoot
$work = Join-Path $project '.build'
$versionLine = Select-String -LiteralPath (Join-Path $project 'circuitbench_gui/app.py') -Pattern '^VERSION = "([0-9A-Za-z.-]+)"$'
if (-not $versionLine) { throw 'Desktop version missing from app.py' }
$version = $versionLine.Matches[0].Groups[1].Value
$distribution = Join-Path (Join-Path $project 'build') $version
$runtime = Join-Path $project 'runtime'
$exe = Join-Path $runtime 'ngspice\bin\ngspice_con.exe'
if (-not (Test-Path -LiteralPath $exe -PathType Leaf)) {
    throw 'Missing runtime\ngspice\bin\ngspice_con.exe.'
}
New-Item -ItemType Directory -Path $work -Force | Out-Null
$oldCache = $env:PYINSTALLER_CONFIG_DIR
$env:PYINSTALLER_CONFIG_DIR = Join-Path $work 'cache'
try {
    $arguments = @(
        '-m', 'PyInstaller', '--name', 'CircuitBench', '--onefile', '--windowed',
        '--noconfirm', '--noupx', '--distpath', $distribution, '--workpath', (Join-Path $work 'work'),
        '--specpath', $work, '--icon', (Join-Path $runtime 'CircuitBench.ico'),
        '--add-data', "$runtime;runtime",
        '--add-data', "$(Join-Path $project 'LICENSE');.",
        '--add-data', "$(Join-Path $project 'README.md');.",
        '--add-data', "$(Join-Path $project 'circuitbench_gui/CircuitBench.qss');circuitbench_gui",
        '--add-data', "$(Join-Path $project 'handwritten/windows_ocr.ps1');handwritten",
        '--add-data', "$(Join-Path $project 'handwritten/web_canvas.html');handwritten",
        (Join-Path $project 'app.py')
    )
    if (-not $IcarusRoot) {
        $candidate = Join-Path $work 'icarus-runtime'
        if (Test-Path -LiteralPath $candidate) { $IcarusRoot = $candidate }
    }
    if ($IcarusRoot) {
        $IcarusRoot = (Resolve-Path -LiteralPath $IcarusRoot).Path
        foreach ($expected in 'bin/iverilog.exe', 'bin/vvp.exe', 'lib/ivl/ivl.exe', 'lib/ivl/vvp.tgt') {
            if (-not (Test-Path -LiteralPath (Join-Path $IcarusRoot $expected) -PathType Leaf)) {
                throw "Icarus runtime is missing $expected."
            }
        }
        $arguments = @($arguments[0..($arguments.Length-2)]) +
            @('--add-data', "$IcarusRoot;runtime/iverilog", $arguments[-1])
    }
    & $Python @arguments
    if ($LASTEXITCODE -ne 0) {
        throw "PyInstaller failed with exit code $LASTEXITCODE."
    }
    $built = Join-Path $distribution 'CircuitBench.exe'
    $destination = Join-Path $project 'CircuitBench.exe'
    $staged = Join-Path $work ("install-" + [guid]::NewGuid() + ".exe")
    try {
        Copy-Item -LiteralPath $built -Destination $staged
        if (Test-Path -LiteralPath $destination) {
            $previous = Join-Path $work ("previous-" + [guid]::NewGuid() + ".exe")
            [IO.File]::Replace($staged, $destination, $previous)
            Remove-Item -LiteralPath $previous -ErrorAction SilentlyContinue
        } else {
            [IO.File]::Move($staged, $destination)
        }
        if ((Get-FileHash -LiteralPath $built).Hash -ne (Get-FileHash -LiteralPath $destination).Hash) {
            throw 'Versioned and root executables differ'
        }
    } finally {
        if (Test-Path -LiteralPath $staged) { Remove-Item -LiteralPath $staged }
    }
} finally {
    $env:PYINSTALLER_CONFIG_DIR = $oldCache
}
