@echo off
chcp 65001 > nul
echo =======================================================================
echo     VERMEG / Legal Advisor AI - Indexation dans le Conteneur Qdrant
echo     Projet : ajout_de_la_loide_finance / vermeg_qdrant
echo =======================================================================
echo.

echo [1/3] Verification des conteneurs du projet...
docker ps --filter "name=vermeg_backend" --format "{{.Names}}" | findstr "vermeg_backend" > nul
if %errorlevel% neq 0 (
    echo [ATTENTION] Le conteneur vermeg_backend n'est pas encore demarre.
    echo Demarrage des conteneurs du projet avec docker compose...
    docker compose up -d
)

echo.
echo [2/3] Indexation des Lois de finances, Investissement, Decrets et Societes...
echo Cible : Conteneur Qdrant du projet (vermeg_qdrant / ajout_de_la_loide_finance)
echo.
docker exec -it vermeg_backend python index_all.py --recreate

echo.
echo [3/3] Indexation de la Reglementation des Changes...
echo.
docker exec -it vermeg_backend python index_exchange.py --recreate

echo.
echo =======================================================================
echo  Indexation terminee avec succes dans ajout_de_la_loide_finance/qdrant !
echo =======================================================================
echo.
echo Vous pouvez visualiser toutes vos collections et points indexes sur :
echo 👉 http://localhost:6333/dashboard
echo.
pause
