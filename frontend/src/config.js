// By default the app talks to the same address it was opened from (Vite forwards the
// requests to the backend). When you deploy, set VITE_API_URL to your backend address.
export const API = import.meta.env.VITE_API_URL || window.location.origin;
export const WS = API.replace(/^http/, "ws");
