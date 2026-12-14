# Day code tu laptop (Windows) len Pi - khong can Pi co Internet.
# (File nay chi dung ky tu ASCII: Windows PowerShell 5.1 doc sai UTF-8 khong BOM.)
# Chay tu bat ky dau, laptop dang noi WiFi XE-PI:
#     powershell -ExecutionPolicy Bypass -File car\deploy\pi-zero\deploy.ps1
# Tuy chon: -PiHost iot@iot.local (qua cap USB)  -SkipBuild (khong build lai giao dien)
# Luu y: chi gui nhung gi DA COMMIT (git archive) + thu muc web/frontend/dist.
param(
    [string]$PiHost = "iot@192.168.4.1",
    [switch]$SkipBuild
)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$root = git rev-parse --show-toplevel
Set-Location $root

if (git status --porcelain) {
    Write-Warning "Co thay doi chua commit - se KHONG duoc gui len Pi."
}

if (-not $SkipBuild) {
    Push-Location web/frontend
    # npm install can Internet: chi chay khi chua co node_modules
    if (-not (Test-Path node_modules)) {
        npm install
        if ($LASTEXITCODE) {
            Pop-Location
            throw "npm install loi (can Internet). Noi WiFi co mang, chay lai 1 lan de build; lan sau o XE-PI van chay duoc."
        }
    }
    npm run build; if ($LASTEXITCODE) { Pop-Location; throw "npm run build loi" }
    Pop-Location
}
if (-not (Test-Path web/frontend/dist/index.html)) {
    throw "Chua co web/frontend/dist - can build giao dien (xem tren)."
}

$tmp = Join-Path $env:TEMP "smartcar.tar"
git archive --format=tar -o $tmp HEAD
tar -rf $tmp web/frontend/dist      # them giao dien da build vao cung goi

Write-Host "Gui code len $PiHost ..."
scp $tmp "${PiHost}:/tmp/smartcar.tar"
if ($LASTEXITCODE) { throw "scp loi" }
# Giu lai .env va .venv tren Pi; thay toan bo code
ssh $PiHost "mkdir -p ~/VatLy_SmartCar && rm -rf ~/VatLy_SmartCar/web/frontend/dist && tar -xf /tmp/smartcar.tar -C ~/VatLy_SmartCar && rm /tmp/smartcar.tar && (systemctl is-enabled smartcar >/dev/null 2>&1 && sudo systemctl restart smartcar smartcar-web || echo 'Chua cai service: chay  bash ~/VatLy_SmartCar/car/deploy/pi-zero/install.sh'); PM=~/VatLy_SmartCar/car/deploy/pi-zero/pi_manager.py; if [ -d /opt/pi-manager ] && ! cmp -s `$PM /opt/pi-manager/pi_manager.py; then sudo cp `$PM /opt/pi-manager/ && sudo systemctl restart pi-manager && echo 'Da cap nhat Pi Manager'; fi"
Remove-Item $tmp
Write-Host "Xong. Mo http://192.168.4.1:8000"
