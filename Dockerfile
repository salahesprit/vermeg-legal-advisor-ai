# =============================================================================
# Dockerfile - Backend FastAPI & Moteur RAG (VERMEG / Legal Advisor AI)
# =============================================================================

# Utilisation de Debian 12 Bookworm (stable LTS) pour une compatibilité parfaite avec PyTorch
FROM python:3.11-slim-bookworm

# Configuration des variables d'environnement
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PORT=8000 \
    HOST=0.0.0.0

WORKDIR /app

# 1. Création des répertoires de données
RUN mkdir -p /app/backend/data /app/knowledge /app/decret_applicatif

# 2. Installation de PyTorch CPU stable avec retry automatique en cas d'instabilité réseau
RUN pip install --no-cache-dir --retries 10 --timeout 120 torch --index-url https://download.pytorch.org/whl/cpu

# 3. Installation des dépendances du projet
COPY Requirements.txt /app/
RUN pip install --no-cache-dir --retries 10 --timeout 120 -r Requirements.txt

# 4. Copie du code source
COPY . /app/

# Exposition du port API
EXPOSE 8000

# Commande de démarrage FastAPI avec Uvicorn
CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000"]
