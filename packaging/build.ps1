# Build the Windows app: a folder with ArcCharCalc.exe and everything it needs (no Python on the target PC).
# Run from anywhere:  .\packaging\build.ps1
# Output goes outside the repo, by default to ../results/app (next to data/ and results/).
# New version: change "version" in pyproject.toml, then run this script again.
param([string]$Out = "$PSScriptRoot\..\..\results\app")

Set-Location "$PSScriptRoot\.."
New-Item -ItemType Directory -Force $Out | Out-Null
$Icon = Join-Path (Resolve-Path $Out) "arccharcalc.ico"
uv run python packaging\make_icon.py $Icon
if ($LASTEXITCODE) { exit $LASTEXITCODE }  # native commands do not stop the script on failure

# --icon: icon of the .exe file; --add-data: the same icon for the window (gui.py looks for it next to itself);
# --copy-metadata: the version from pyproject.toml, read by importlib.metadata.version() in the window title and the database.
uv run pyinstaller packaging\gui_entry.py --name ArcCharCalc --onedir --windowed --noconfirm `
    --icon $Icon --add-data "$Icon;arccharcalc" --copy-metadata arccharcalc `
    --distpath "$Out\dist" --workpath "$Out\build" --specpath "$Out"
if ($LASTEXITCODE) { exit $LASTEXITCODE }
Write-Host "App: $(Resolve-Path "$Out\dist\ArcCharCalc\ArcCharCalc.exe")"

# Installer (Inno Setup, installed once with: winget install JRSoftware.InnoSetup)
$Iscc = @("$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe", "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe") |
    Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $Iscc) { Write-Error "Inno Setup not found: winget install JRSoftware.InnoSetup"; exit 1 }
$Version = uv run python -c "from importlib.metadata import version; print(version('arccharcalc'))"  # same source as the app
& $Iscc /Q "/DAppVersion=$Version" "/DOut=$(Resolve-Path $Out)" packaging\installer.iss
if ($LASTEXITCODE) { exit $LASTEXITCODE }
Write-Host "Installer: $(Resolve-Path "$Out\ArcCharCalc-$Version-Setup.exe")"
