# Установка окружения для проекта «Анализ экономики региона» (Windows, PowerShell).
#
#   powershell -ExecutionPolicy Bypass -File setup.ps1
#
# Ставит зависимости в пользовательский site-packages (без прав администратора)
# и проверяет, что всё импортируется.

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$candidates = @(@{ exe = "py"; prefix = @("-3.12") },
                @{ exe = "py"; prefix = @("-3.11") },
                @{ exe = "python"; prefix = @() })
$py = $null
foreach ($c in $candidates) {
    if (-not (Get-Command $c.exe -ErrorAction SilentlyContinue)) { continue }
    $prefix = $c.prefix
    $version = & $c.exe @prefix -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null
    if ($LASTEXITCODE -eq 0 -and $version -match "^3\.(1[0-9]|[2-9][0-9])$") { $py = $c; break }
}

if (-not $py) {
    Write-Host "Не найден Python 3.10+." -ForegroundColor Red
    Write-Host "Установите Python с python.org (галочка «Add python.exe to PATH»)."
    exit 1
}

$prefix = $py.prefix
Write-Host "Python: $($py.exe) $prefix ($version)" -ForegroundColor Green
Write-Host "Ставлю зависимости из requirements.txt..."
& $py.exe @prefix -m pip install --user -r requirements.txt pypdf
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "Проверяю импорты..."
& $py.exe @prefix -c "import docx, lxml, numpy, openpyxl, osmium, pptx, pypdf; print('все зависимости на месте')"
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host ""
Write-Host "Готово. Дальше:" -ForegroundColor Green
Write-Host "  .\run.cmd                     — меню: выбрать регион и действие"
Write-Host "  .\run.cmd --list              — этапы и состояние результатов"
Write-Host "  .\run.cmd --region ulyanovskaya --to card --force"
