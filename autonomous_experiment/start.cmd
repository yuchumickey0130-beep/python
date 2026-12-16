@echo off
setlocal
set "EXPERIMENT_APP_DIR=%~dp0"
set "EXPERIMENT_LAN=0"
set "EXPERIMENT_CHECK=0"
set "EXPERIMENT_REMOTE=0"
set "EXPERIMENT_REMOTE_SSH=0"
set "EXPERIMENT_SETUP_REMOTE=0"
set "EXPERIMENT_STREAMLIT=0"
if /I "%~1"=="-Lan" set "EXPERIMENT_LAN=1"
if /I "%~1"=="-Check" set "EXPERIMENT_CHECK=1"
if /I "%~1"=="-Remote" set "EXPERIMENT_REMOTE=1"
if /I "%~1"=="-RemoteSsh" set "EXPERIMENT_REMOTE_SSH=1"
if /I "%~1"=="-SetupRemote" set "EXPERIMENT_SETUP_REMOTE=1"
if /I "%~1"=="-Streamlit" set "EXPERIMENT_STREAMLIT=1"
powershell.exe -NoProfile -Command "$taskPython=$null; $taskCmd=Get-Command python -ErrorAction SilentlyContinue; if($taskCmd -and $taskCmd.Source -notlike '*\Microsoft\WindowsApps\python.exe'){$taskPython=$taskCmd.Source}; if(-not $taskPython){$taskFound=@(Get-ChildItem -Path ($env:LOCALAPPDATA+'\Programs\Python\Python*\python.exe') -ErrorAction SilentlyContinue | Sort-Object FullName -Descending); if($taskFound.Count){$taskPython=$taskFound[0].FullName}}; if(-not $taskPython){foreach($taskApp in @(Get-AppxPackage -Name 'OpenAI.CodexPrimaryRuntime*' -ErrorAction SilentlyContinue | Sort-Object Version -Descending)){$taskCandidate=Join-Path $taskApp.InstallLocation 'dependencies\python\python.exe'; if(Test-Path -LiteralPath $taskCandidate){$taskPython=$taskCandidate; break}}}; if(-not $taskPython){Write-Error 'Python 3.10+ is required. Install Python or run launch.py with your python.exe.'; exit 1}; & $taskPython -X utf8 (Join-Path $env:EXPERIMENT_APP_DIR 'launch.py'); exit $LASTEXITCODE"
set "EXPERIMENT_EXIT=%ERRORLEVEL%"
if not "%EXPERIMENT_EXIT%"=="0" pause
exit /b %EXPERIMENT_EXIT%
