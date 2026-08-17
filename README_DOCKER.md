# 🐳 Guide de Déploiement Docker — VERMEG / Legal Advisor AI

Ce guide explique comment construire, démarrer et administrer la plateforme **VERMEG / Legal Advisor AI** en utilisant Docker et Docker Compose.

---

## 📋 Prérequis

1. **Docker Desktop** installé et en cours d'exécution sur votre machine.
2. **Ollama** lancé en local sur votre machine avec le modèle **Ministral 8B** (si vous souhaitez exécuter la génération IA en local) :
   ```bash
   ollama run "Ministral 8B"
   ```

---

## 🚀 Démarrage Rapide (1-Clic)

### Sous Windows :
Double-cliquez simplement sur le fichier **`lancer_docker.bat`** ou exécutez dans un terminal PowerShell :

```powershell
docker compose up --build -d
```

---

## 🌐 URLs d'Accès aux Services

Une fois les conteneurs démarrés :

| Service | URL d'accès | Description |
| :--- | :--- | :--- |
| **Frontend React (SPA)** | [http://localhost:5173](http://localhost:5173) ou [http://localhost](http://localhost) | Interface utilisateur et console d'administration |
| **API Backend FastAPI** | [http://localhost:8000/docs](http://localhost:8000/docs) | Swagger interactif et documentation OpenAPI |
| **Dashboard Qdrant** | [http://localhost:6333/dashboard](http://localhost:6333/dashboard) | Visualisation des collections vectorielles et payloads |

---

## 📦 Architecture des Services Docker

```
                                      ┌────────────────────────┐
                                      │   Navigateur Client    │
                                      └───────────┬────────────┘
                                                  │
                                   Ports 5173 / 80│
                                                  ▼
                                      ┌────────────────────────┐
                                      │    vermeg_frontend     │ (Nginx Alpine + React SPA)
                                      └───────────┬────────────┘
                                                  │
                                       /api/ proxy│ (Réseau interne vermeg_network)
                                                  ▼
                                      ┌────────────────────────┐
                                      │     vermeg_backend     │ (FastAPI + Moteur RAG)
                                      └─────┬────────────┬─────┘
                                            │            │
                           Port 6333 / gRPC │            │ Port 11434 (host.docker.internal)
                                            ▼            ▼
                   ┌────────────────────────┐    ┌────────────────────────┐
                   │     vermeg_qdrant      │    │      Ollama Host       │
                   │ (Base Qdrant Vector DB)│    │   (Ministral 8B LLM)   │
                   └────────────────────────┘    └────────────────────────┘
```

---

## 💾 Persistance des Données (Volumes)

- **Base de données SQLite** (`./backend/data`) : Vos comptes utilisateurs, sessions, rôles et préférences sont conservés même après redémarrage ou suppression des conteneurs.
- **Stockage Qdrant** (`./qdrant_data`) : L'ensemble des points vectorisés et des index de collections est préservé de manière persistante sur le disque hôte.

---

## 🛠️ Commandes Utiles

- **Afficher les logs en direct de tous les services :**
  ```bash
  docker compose logs -f
  ```
- **Afficher les logs du backend uniquement :**
  ```bash
  docker compose logs -f backend
  ```
- **Arrêter tous les conteneurs :**
  ```bash
  docker compose down
  ```
- **Reconstruire les images après modification du code :**
  ```bash
  docker compose up --build -d
  ```
- **Vérifier l'état de santé des conteneurs :**
  ```bash
  docker compose ps
  ```
