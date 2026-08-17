/**
 * Gestionnaire du flux OAuth 2.0 (Google Identity & Microsoft Entra ID) pour le frontend React.
 */

import { apiService } from './api';
import type { OAuthConfig } from './api';

// Cache de la configuration OAuth reçue du backend
let cachedConfig: OAuthConfig | null = null;

export async function fetchOAuthConfig(): Promise<OAuthConfig> {
  if (cachedConfig) return cachedConfig;
  try {
    const config = await apiService.getOAuthConfig();
    cachedConfig = config;
    return config;
  } catch (error) {
    console.warn('Configuration OAuth indisponible:', error);
    return {
      is_google_configured: false,
      is_microsoft_configured: false,
    };
  }
}

/**
 * Ouvre une fenêtre popup centrée pour le flux d'autorisation OAuth.
 */
function openCenteredPopup(url: string, title: string, w = 520, h = 640): Window | null {
  const dualScreenLeft = window.screenLeft !== undefined ? window.screenLeft : window.screenX;
  const dualScreenTop = window.screenTop !== undefined ? window.screenTop : window.screenY;

  const width = window.innerWidth || document.documentElement.clientWidth || screen.width;
  const height = window.innerHeight || document.documentElement.clientHeight || screen.height;

  const systemZoom = width / window.screen.availWidth;
  const left = (width - w) / 2 / systemZoom + dualScreenLeft;
  const top = (height - h) / 2 / systemZoom + dualScreenTop;

  return window.open(
    url,
    title,
    `scrollbars=yes, width=${w / systemZoom}, height=${h / systemZoom}, top=${top}, left=${left}`
  );
}

/**
 * Lance le flux OAuth Google via Google Identity Services ou Authorization Code Popup.
 */
export async function triggerGoogleOAuth(config: OAuthConfig): Promise<{ token?: string; code?: string; redirect_uri?: string }> {
  // Mode Démo instantané sans configuration requise
  if (!config.is_google_configured || !config.google_client_id) {
    return { token: 'demo_google_token' };
  }

  const clientId = config.google_client_id;
  const redirectUri = window.location.origin;
  const state = Math.random().toString(36).substring(2, 15);
  const nonce = Math.random().toString(36).substring(2, 15);

  const authUrl = `https://accounts.google.com/o/oauth2/v2/auth?client_id=${encodeURIComponent(
    clientId
  )}&response_type=token%20id_token&redirect_uri=${encodeURIComponent(
    redirectUri
  )}&scope=openid%20profile%20email&state=${state}&nonce=${nonce}`;

  return new Promise((resolve, reject) => {
    const popup = openCenteredPopup(authUrl, 'Connexion avec Google');
    if (!popup) {
      return reject(new Error('La popup de connexion a été bloquée par votre navigateur.'));
    }

    const timer = setInterval(() => {
      if (popup.closed) {
        clearInterval(timer);
        window.removeEventListener('message', handleMessage);
        // Note: si fermé sans message, rejet propre
        reject(new Error("L'authentification Google a été interrompue ou fermée."));
        return;
      }

      try {
        if (popup.location && popup.location.href.includes(window.location.origin)) {
          const hash = popup.location.hash || '';
          const search = popup.location.search || '';
          const params = new URLSearchParams(hash.startsWith('#') ? hash.substring(1) : search);

          const idToken = params.get('id_token');
          const accessToken = params.get('access_token');
          const code = params.get('code');
          const err = params.get('error');

          if (err) {
            clearInterval(timer);
            popup.close();
            return reject(new Error(`Erreur Google OAuth : ${err}`));
          }

          if (idToken || accessToken || code) {
            clearInterval(timer);
            popup.close();
            return resolve({
              token: idToken || accessToken || undefined,
              code: code || undefined,
              redirect_uri: redirectUri,
            });
          }
        }
      } catch {
        // Ignorer les erreurs Cross-Origin tant que la popup est sur google.com
      }
    }, 400);

    const handleMessage = (event: MessageEvent) => {
      if (event.origin !== window.location.origin) return;
      if (event.data?.type === 'OAUTH_GOOGLE_CALLBACK') {
        clearInterval(timer);
        window.removeEventListener('message', handleMessage);
        if (event.data.error) {
          reject(new Error(event.data.error));
        } else {
          resolve(event.data.payload);
        }
      }
    };
    window.addEventListener('message', handleMessage);
  });
}

/**
 * Lance le flux OAuth Microsoft (Entra ID) via Authorization Code Popup.
 */
export async function triggerMicrosoftOAuth(config: OAuthConfig): Promise<{ token?: string; code?: string; redirect_uri?: string }> {
  // Mode Démo instantané sans configuration requise
  if (!config.is_microsoft_configured || !config.microsoft_client_id) {
    return { token: 'demo_microsoft_token' };
  }

  const clientId = config.microsoft_client_id;
  const tenant = config.microsoft_client_id ? 'common' : 'common';
  const redirectUri = window.location.origin;
  const state = Math.random().toString(36).substring(2, 15);

  const authUrl = `https://login.microsoftonline.com/${tenant}/oauth2/v2.0/authorize?client_id=${encodeURIComponent(
    clientId
  )}&response_type=code&redirect_uri=${encodeURIComponent(
    redirectUri
  )}&response_mode=query&scope=User.Read%20openid%20profile%20email&state=${state}`;

  return new Promise((resolve, reject) => {
    const popup = openCenteredPopup(authUrl, 'Connexion avec Microsoft');
    if (!popup) {
      return reject(new Error('La popup de connexion a été bloquée par votre navigateur.'));
    }

    const timer = setInterval(() => {
      if (popup.closed) {
        clearInterval(timer);
        reject(new Error("L'authentification Microsoft a été interrompue ou fermée."));
        return;
      }

      try {
        if (popup.location && popup.location.href.includes(window.location.origin)) {
          const search = popup.location.search || '';
          const hash = popup.location.hash || '';
          const params = new URLSearchParams(search || (hash.startsWith('#') ? hash.substring(1) : ''));

          const code = params.get('code');
          const token = params.get('access_token') || params.get('id_token');
          const err = params.get('error') || params.get('error_description');

          if (err) {
            clearInterval(timer);
            popup.close();
            return reject(new Error(`Erreur Microsoft OAuth : ${err}`));
          }

          if (code || token) {
            clearInterval(timer);
            popup.close();
            return resolve({
              code: code || undefined,
              token: token || undefined,
              redirect_uri: redirectUri,
            });
          }
        }
      } catch {
        // Ignorer les erreurs Cross-Origin tant que la popup est sur microsoftonline.com
      }
    }, 400);
  });
}
