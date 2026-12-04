param([string]$PythonExe, [switch]$Lan, [switch]$Check, [switch]$Remote, [switch]$SetupRemote, [switch]$RemoteSsh)
$ErrorActionPreference = 'Stop'
if (-not $PythonExe) {
    $taskPythonCommand = Get-Command python -ErrorAction SilentlyContinue
    if ($taskPythonCommand -and $taskPythonCommand.Source -notlike '*\Microsoft\WindowsApps\python.exe') {
        $PythonExe = $taskPythonCommand.Source
    }
}
if (-not $PythonExe) {
    $taskPythonCandidates = @(Get-ChildItem -Path "$env:LOCALAPPDATA\Programs\Python\Python*\python.exe" -ErrorAction SilentlyContinue)
    if ($taskPythonCandidates.Count) {
        $PythonExe = ($taskPythonCandidates | Sort-Object FullName -Descending | Select-Object -First 1).FullName
    }
}
if (-not $PythonExe -and (Get-Command Get-AppxPackage -ErrorAction SilentlyContinue)) {
    foreach ($taskRuntimePackage in @(Get-AppxPackage -Name 'OpenAI.CodexPrimaryRuntime*' -ErrorAction SilentlyContinue | Sort-Object Version -Descending)) {
        $taskRuntimePython = Join-Path $taskRuntimePackage.InstallLocation 'dependencies\python\python.exe'
        if (Test-Path -LiteralPath $taskRuntimePython) { $PythonExe = $taskRuntimePython; break }
    }
}
if (-not $PythonExe) { throw 'Python 3.10以上が必要です。-PythonExeで場所を指定することもできます。' }
$taskLaunchArgs = @()
if ($Lan) { $taskLaunchArgs += '--lan' }
if ($Check) { $taskLaunchArgs += '--check' }
if ($Remote) { $taskLaunchArgs += '--remote' }
if ($RemoteSsh) { $taskLaunchArgs += '--remote-ssh' }
if ($SetupRemote) { $taskLaunchArgs += '--setup-remote' }
& $PythonExe -X utf8 (Join-Path $PSScriptRoot 'launch.py') @taskLaunchArgs
exit $LASTEXITCODE
