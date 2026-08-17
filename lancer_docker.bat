@echo off
chcp 65001 > nul
echo =======================================================================
echo     VERMEG / Legal Advisor AI - Lancement avec Docker Compose
echo =======================================================================
echo.
echo [1/3] Verification de Docker...
docker --version > nul 2>&1
if %errorlevel% neq 0 (
    echo [ERREUR] Docker n'est pas installe ou Docker Desktop n'est pas demarre.
    echo Veuillez lancer Docker Desktop puis reessayer.
    pause
    exit /b 1
)

echo [2/3] Construction et demarrage des conteneurs (Backend + Frontend + Qdrant)...
docker compose up --build -d

echo.
echo =======================================================================
echo  Tous les services ont ete demarres avec succes !
echo =======================================================================
echo.
echo   * Application Frontend : http://localhost:5173  (ou http://localhost)
echo   * API Backend FastAPI  : http://localhost:8000/docs
echo   * Dashboard Qdrant Web : http://localhost:6333/dashboard
echo.
echo Pour arreter les conteneurs : docker compose down
echo Pour voir les logs en direct : docker compose logs -f
echo.
pause
