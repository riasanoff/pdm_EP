# Автобэкап PDM. Запуск: раз в сутки в 19:00.
# Хранит последние 10 копий, старые удаляет.

$ErrorActionPreference = "Stop"
$date = Get-Date -Format "yyyy-MM-dd_HH-mm"
$backupDir = "C:\pdm_backups\snapshot_$date"
$keep = 10  # сколько копий хранить

# Создаём папку
New-Item -ItemType Directory -Force -Path $backupDir | Out-Null
New-Item -ItemType Directory -Force -Path "C:\pdm_backups" | Out-Null

# 1. Дамп БД
Set-Location C:\pdm
docker compose exec -T db pg_dump -U pdm -d pdm -F c -f /tmp/pdm.dump
docker compose cp db:/tmp/pdm.dump "$backupDir\db.dump"

# 2. Код + конфиги
Copy-Item -Recurse C:\pdm\app "$backupDir\app"
Copy-Item C:\pdm\docker-compose.yml "$backupDir\docker-compose.yml"
Copy-Item -Recurse C:\pdm\nginx "$backupDir\nginx"

# 3. Медиа (через robocopy)
robocopy C:\pdm\data\media "$backupDir\media" /MIR /NFL /NDL /NJH /NJS /NC /NS /NP | Out-Null

# 4. Чистим мусор из кода
Get-ChildItem -Path "$backupDir\app" -Recurse -Include "__pycache__","*.pyc" |
    Remove-Item -Recurse -Force -ErrorAction SilentlyContinue

# 5. Упаковываем в zip
Compress-Archive -Path "$backupDir\*" -DestinationPath "$backupDir.zip" -Force
Remove-Item -Recurse -Force $backupDir

# 6. Удаляем старые копии (оставляем последние $keep)
Get-ChildItem "C:\pdm_backups\snapshot_*.zip" |
    Sort-Object LastWriteTime -Descending |
    Select-Object -Skip $keep |
    Remove-Item -Force

Write-Host "Backup complete: $backupDir.zip"