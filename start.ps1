# Start script: launch Flask backend (5000) and React frontend (5173)
$ErrorActionPreference = 'Stop'

Write-Host "=============================================" -ForegroundColor Cyan
Write-Host " NebulaTech Enterprise Policy & CS Agent" -ForegroundColor Cyan
Write-Host "=============================================" -ForegroundColor Cyan

Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd e:\Agent\backend; .\.venv\Scripts\python.exe app.py"
Start-Sleep -Seconds 2
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd e:\Agent\frontend; npm run dev"

Write-Host "Backend API : http://127.0.0.1:5000" -ForegroundColor Green
Write-Host "Frontend UI : http://127.0.0.1:5173" -ForegroundColor Green
