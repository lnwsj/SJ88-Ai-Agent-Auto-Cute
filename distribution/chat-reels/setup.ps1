# Run from the extracted Windows kit. Dependencies are installed only into its own .venv.
[CmdletBinding()]
param([string]$PythonExe)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$env:PYTHONUTF8 = '1'
if (-not $PythonExe) {
    if (Get-Command py -ErrorAction SilentlyContinue) {
        $PythonExe = (& py -3.11 -c "import sys; print(sys.executable)" 2>$null)
    }
}
if (-not $PythonExe -or -not (Test-Path -LiteralPath $PythonExe -PathType Leaf)) {
    throw 'Install runtime\installers\python-3.11.9-amd64.exe, then reopen PowerShell, or use -PythonExe with the full path to 64-bit Python 3.11.'
}
function Run-Python([string]$Exe, [string[]]$Arguments) {
    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Python exited with code $LASTEXITCODE. See the output above." }
}
Run-Python $PythonExe @('-c', 'import sys; sys.exit(int(sys.version_info[:2] != (3,11) or sys.maxsize <= 2**32))')
Run-Python $PythonExe @('check_bundle.py')
$venvPython = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $venvPython)) {
    Run-Python $PythonExe @('-m','venv','.venv')
}
Run-Python $venvPython @('-m','pip','--disable-pip-version-check','install','--no-index','--find-links','runtime/wheels','-r','requirements-win311.txt')
Run-Python $venvPython @('-m','pip','--disable-pip-version-check','install','--no-index','--find-links','runtime/wheels','--no-deps','deepfilternet==0.5.6','deepfilterlib==0.5.6')
if (-not (Test-Path -LiteralPath '.env')) {
    [IO.File]::WriteAllText((Join-Path $PSScriptRoot '.env'), "GOOGLE_TTS_API_KEYS=" + [Environment]::NewLine, [Text.UTF8Encoding]::new($false))
}
$doctorOutput = & $venvPython 'scripts/autocute.py' 'doctor' '--json'
$doctorExit = $LASTEXITCODE
$doctor = $doctorOutput | Out-String | ConvertFrom-Json
$issues = @($doctor.issues | Where-Object { $_ -and $_ -ne 'no_google_api_keys_configured' })
if ($issues.Count -or ($doctorExit -ne 0 -and $doctor.issues -notcontains 'no_google_api_keys_configured')) {
    throw ("Doctor could not verify this installation: " + ($doctor.issues -join ', '))
}
Write-Output ("FFmpeg: " + $doctor.checks.ffmpeg.ffmpeg)
Write-Output ("CUDA: " + $doctor.checks.compute.cuda_available + " / Thai font: " + $doctor.checks.thai_font.family)
if ($doctor.issues -contains 'no_google_api_keys_configured') {
    Write-Output 'Script preview is ready. Add your Google TTS keys to .env before generating a fresh voice.'
}
Write-Output 'Ready. Open this extracted folder in Codex. Read docs/CHAT_REELS_LUNA.html and run $sj88-chat-reels.'
