@echo off
setlocal
set "BOT_APP_DIR=%~dp0"
set "BOT_RUN_SEED=%~1"
set "BOT_RUN_REPLICATES=%~2"
if not defined BOT_RUN_SEED set "BOT_RUN_SEED=20261207"
if not defined BOT_RUN_REPLICATES set "BOT_RUN_REPLICATES=1"
powershell.exe -NoProfile -Command "$taskPython=$null; $taskCmd=Get-Command python -ErrorAction SilentlyContinue; if($taskCmd -and $taskCmd.Source -notlike '*\Microsoft\WindowsApps\python.exe'){$taskPython=$taskCmd.Source}; if(-not $taskPython){$taskFound=@(Get-ChildItem -Path ($env:LOCALAPPDATA+'\Programs\Python\Python*\python.exe') -ErrorAction SilentlyContinue | Sort-Object FullName -Descending); if($taskFound.Count){$taskPython=$taskFound[0].FullName}}; if(-not $taskPython){foreach($taskApp in @(Get-AppxPackage -Name 'OpenAI.CodexPrimaryRuntime*' -ErrorAction SilentlyContinue | Sort-Object Version -Descending)){$taskCandidate=Join-Path $taskApp.InstallLocation 'dependencies\python\python.exe'; if(Test-Path -LiteralPath $taskCandidate){$taskPython=$taskCandidate; break}}}; if(-not $taskPython){Write-Error 'Python 3.10+ is required.'; exit 1}; & $taskPython -X utf8 (Join-Path $env:BOT_APP_DIR 'run.py') --seed $env:BOT_RUN_SEED --replicates $env:BOT_RUN_REPLICATES; exit $LASTEXITCODE"
set "BOT_RUN_EXIT=%ERRORLEVEL%"
if not "%BOT_RUN_EXIT%"=="0" pause
exit /b %BOT_RUN_EXIT%
