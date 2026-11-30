$ErrorActionPreference='Stop'
$projectRoot=[IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$pythonPath=Join-Path $projectRoot '.venv\Scripts\python.exe'
if(-not (Test-Path -LiteralPath $pythonPath)){
    py -3.12 -m venv (Join-Path $projectRoot '.venv')
    if($LASTEXITCODE -ne 0){throw 'Please install Python 3.12 first.'}
}
& $pythonPath -m pip install -e ($projectRoot+'[dev]')
if($LASTEXITCODE -ne 0){throw 'Dependency installation failed.'}
Write-Output 'Environment ready. Run scripts\run.py --download-models to explicitly install local models.'
