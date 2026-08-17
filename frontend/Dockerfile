# =============================================================================
# Dockerfile - Frontend React / Vite / TypeScript (VERMEG / Legal Advisor AI)
# =============================================================================

FROM nginx:alpine AS runner

# 1. Copie de la configuration Nginx avec support explicite des modules ESM (.mjs)
COPY nginx.conf /etc/nginx/conf.d/default.conf

# 2. Copie du build de production optimisé
COPY dist /usr/share/nginx/html

# Exposition du port HTTP
EXPOSE 80

# Démarrage de Nginx en premier plan
CMD ["nginx", "-g", "daemon off;"]
