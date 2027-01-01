# Use an isolated CPython 3.12 environment with requirements-dev.txt.
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Push-Location $Root
try {
    $npmApp = (Get-Command npm -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
    Push-Location studio
    try {
        & $npmApp ci --no-audit --no-fund --ignore-scripts
        if ($LASTEXITCODE) { throw "Dependency installation failed" }
        & $npmApp run check
        if ($LASTEXITCODE) { throw "TypeScript check failed" }
        & $npmApp run build -- --logLevel warn
        if ($LASTEXITCODE) { throw "Web build failed" }
    } finally {
        Pop-Location
    }
    New-Item -ItemType Directory -Path artifacts -Force | Out-Null
    & "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /platform:x64 /out:artifacts\IsolatedRun.exe native\IsolatedRun.cs
    if ($LASTEXITCODE) { throw "Isolated runner build failed" }
    $NodeBinary = node -p "process.execPath"
    if ($LASTEXITCODE) { throw "Cannot resolve node.exe" }
    python -B packaging\build_runtime.py "$NodeBinary"
    if ($LASTEXITCODE) { throw "Runtime build failed" }
    python -B -m PyInstaller --onefile --name AgentRelayOffice --paths "$Root\app" --specpath artifacts --workpath artifacts/officebuild --distpath artifacts/lab --log-level WARN --copy-metadata mcp --hidden-import uvicorn.logging --collect-submodules uvicorn --exclude-module PySide6 --exclude-module torch --exclude-module numpy --exclude-module pandas --exclude-module scipy --exclude-module matplotlib --exclude-module IPython --exclude-module pytest --exclude-module tkinter --add-data "$Root\artifacts\runtime.zip;." --add-data "$Root\artifacts\node-runtime.zip;." --add-binary "$Root\artifacts\IsolatedRun.exe;." --add-data "$Root\version.json;." --add-data "$Root\studio\dist;studio/dist" app\office_launcher.py
    if ($LASTEXITCODE) { throw "EXE build failed" }
    $WpfDir = "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\WPF"
    & "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /codepage:65001 /platform:x64 /target:winexe /r:"$WpfDir\PresentationFramework.dll" /r:"$WpfDir\PresentationCore.dll" /r:"$WpfDir\WindowsBase.dll" /r:"$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\System.Xaml.dll" /r:"$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\System.Windows.Forms.dll" /resource:artifacts\lab\AgentRelayOffice.exe,OfficePayload /out:artifacts\lab\AgentRelaySetup.exe native\OfficeSetup.cs
    if ($LASTEXITCODE) { throw "Installer build failed" }
} finally {
    Pop-Location
}
