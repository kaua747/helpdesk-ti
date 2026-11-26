$ErrorActionPreference = 'Stop'
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$venvPython = Join-Path $repoRoot '.venv\Scripts\python.exe'

if (-not (Test-Path -LiteralPath $venvPython)) {
    $pythonExe = $null
    $pythonInstallRoot = Join-Path $env:LOCALAPPDATA 'Python'
    if (Test-Path -LiteralPath $pythonInstallRoot) {
        $pythonExe = Get-ChildItem -LiteralPath $pythonInstallRoot -Directory -Filter 'pythoncore-*' |
            Sort-Object Name -Descending |
            ForEach-Object { Join-Path $_.FullName 'python.exe' } |
            Where-Object { Test-Path -LiteralPath $_ } |
            Select-Object -First 1
    }
    if (-not $pythonExe) {
        $pythonCommand = Get-Command python -ErrorAction Stop
        $pythonExe = $pythonCommand.Source
    }
    & $pythonExe -m venv (Join-Path $repoRoot '.venv')
    if ($LASTEXITCODE -ne 0) { throw 'Não foi possível criar o ambiente virtual.' }
}

& $venvPython -m pip install -r (Join-Path $repoRoot 'requirements-dev.txt')
if ($LASTEXITCODE -ne 0) { throw 'A instalação das dependências falhou.' }
Write-Host 'Ambiente pronto. Execute a tarefa Helpdesk: Testar arquitetura local.'
