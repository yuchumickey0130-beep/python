param([string]$PythonExe, [switch]$Lan, [switch]$Check)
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
    $taskRuntimePackages = @(Get-AppxPackage -Name 'OpenAI.CodexPrimaryRuntime*' -ErrorAction SilentlyContinue | Sort-Object Version -Descending)
    foreach ($taskRuntimePackage in $taskRuntimePackages) {
        $taskRuntimePython = Join-Path $taskRuntimePackage.InstallLocation 'dependencies\python\python.exe'
        if (Test-Path -LiteralPath $taskRuntimePython) { $PythonExe = $taskRuntimePython; break }
    }
}
if (-not $PythonExe) {
    throw 'Python 3.10以上が必要です。インストール後に再実行するか、-PythonExe でpython.exeの場所を指定してください。'
}
& $PythonExe -c 'import sys; print(sys.version); sys.exit(0 if sys.version_info >= (3,10) else 1)'
if ($LASTEXITCODE -ne 0) { throw 'Python 3.10以上で実行してください。' }
if ($Check) { Write-Output "実行環境の確認ができました: $PythonExe"; return }
$taskPassword = Read-Host '管理者パスワードを設定してください 12文字以上' -AsSecureString
$taskCredential = [System.Net.NetworkCredential]::new('', $taskPassword)
$env:EXPERIMENT_ADMIN_PASSWORD = $taskCredential.Password
$taskBindAddress = if ($Lan) { '0.0.0.0' } else { '127.0.0.1' }
try {
    & $PythonExe -X utf8 (Join-Path $PSScriptRoot 'server.py') --host $taskBindAddress --port 8502
    if ($LASTEXITCODE -ne 0) { throw 'サーバーの起動に失敗しました。上のエラーを確認してください。' }
} finally {
    Remove-Item Env:EXPERIMENT_ADMIN_PASSWORD -ErrorAction SilentlyContinue
}
