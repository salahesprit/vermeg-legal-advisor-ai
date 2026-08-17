@echo off
chcp 65001 > nul
echo =======================================================================
echo     VERMEG / Legal Advisor AI - Lancement en Mode Local
echo =======================================================================
echo.

echo [1/3] Demarrage du Backend FastAPI (Port 8000)...
start "VERMEG - Backend FastAPI" cmd /k "cd /d "%~dp0" && .\.venv\Scripts\python.exe -m uvicorn backend.main:app --reload --port 8000"

echo [2/3] Demarrage du Frontend React Vite (Port 5173)...
start "VERMEG - Frontend React" cmd /k "cd /d "%~dp0frontend" && npm run dev"

echo.
echo =======================================================================
echo  Serveurs locaux demarres dans deux fenetres separees !
echo =======================================================================
echo.
echo   * Application Frontend : http://localhost:5173
echo   * API Swagger Backend  : http://localhost:8000/docs
echo   * Qdrant Dashboard     : http://localhost:6333/dashboard
echo.
echo Vous pouvez fermer les fenetres ouvertes pour arreter les serveurs.
echo.
pause
