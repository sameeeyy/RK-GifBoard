# Construit dist\RK GifBoard\RK GifBoard.exe. A lancer depuis le dossier du projet.
# Si le programme est ouvert, donner un autre dossier : le construire effacerait des fichiers qu'il utilise.
param([string]$Dist = 'dist')
if (Get-Process 'RK GifBoard' -ErrorAction SilentlyContinue | Where-Object { $_.Path -like ((Join-Path (Get-Location) $Dist) + '\*') }) {
    Write-Host 'RK GifBoard est ouvert : fermez-le avant de le reconstruire.'
    exit 1
}
# PyInstaller ecrit ses messages sur la sortie d'erreur : ce ne sont pas des echecs.
$ErrorActionPreference = 'Continue'
$python = '.\.venv\Scripts\python.exe'
& $python packaging\make_icon.py
if ($LASTEXITCODE) { exit $LASTEXITCODE }
$icon = (Resolve-Path packaging\icon.ico).Path
$data = (Resolve-Path rk_gifboard\ui\icon.png).Path + ';rk_gifboard/ui'
& $python -m PyInstaller packaging\launch.py --name 'RK GifBoard' --onedir --windowed --noconfirm --clean `
    --paths . --icon $icon --add-data $data --specpath build --distpath $Dist --log-level WARN `
    --hidden-import keyring.backends.Windows --exclude-module tkinter
exit $LASTEXITCODE
