@echo off
chcp 65001 > nul
echo =======================================================================
echo     VERMEG / Legal Advisor AI - Reparation Rapide de Docker Desktop
echo =======================================================================
echo.
echo [1/3] Fermeture des processus Docker en suspens...
taskkill /F /IM "Docker Desktop.exe" > nul 2>&1
taskkill /F /IM "com.docker.backend.exe" > nul 2>&1
taskkill /F /IM "com.docker.build.exe" > nul 2>&1
taskkill /F /IM "docker.exe" > nul 2>&1

echo [2/3] Reinitialisation de la machine virtuelle WSL2...
wsl --shutdown > nul 2>&1
timeout /t 2 /nobreak > nul

echo [3/3] Demarrage de Docker Desktop en mode Administrateur...
powershell -Command "Start-Process 'C:\Program Files\Docker\Docker\Docker Desktop.exe' -Verb RunAs"

echo.
echo =======================================================================
echo  Docker Desktop est en cours de redemarrage propre !
echo =======================================================================
echo.
echo Veuillez patienter 15 a 30 secondes que Docker Desktop devienne vert.
echo Une fois pret, lancez : lancer_docker.bat
echo.
pause
