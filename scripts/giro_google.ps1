# Giro Google giornaliero di MiniPa (al massimo 30 richieste, gratis): rinnova le zone con dati
# più vecchi di 18 giorni, aggiorna i punti "da confermare" e li pubblica su GitHub.
$ErrorActionPreference = "Stop"
Set-Location "K:\01_LAVORO\09_SVILUPPO\20261121_MINIPA"
$log = "data\raw\giro_google.log"
"=== $(Get-Date -Format s) ===" | Out-File -Append -Encoding utf8 $log
& .venv\Scripts\python.exe -m src.fetch_places --vai *>> $log
& .venv\Scripts\python.exe -m src.places_match *>> $log
git add data/manual/google_da_confermare.csv
git diff --cached --quiet
if ($LASTEXITCODE -ne 0) {
    git commit -m "Giro Google giornaliero: aggiorna i punti da confermare" *>> $log
    git push *>> $log
}
