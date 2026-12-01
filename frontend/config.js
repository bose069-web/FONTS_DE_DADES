/* Font de Dades · configuració del frontend.
 *
 * API_URL
 *   "auto" → si la pàgina es serveix per http(s) (servidor_dev.py), fa servir aquest mateix servidor: <origen>/v1.
 *            Si s'obre index.html directament (file://), funciona com la maqueta, amb dades al navegador.
 *   ""     → sempre maqueta, sense backend.
 *   "https://api.exemple.cat/v1" → una API concreta.
 *
 * AUTH
 *   "dev"      → servidor de desenvolupament (POST /v1/dev/token). Només l'usuari, sense contrasenya.
 *   "supabase" → Supabase Auth amb correu i contrasenya. Cal SUPABASE_URL i SUPABASE_ANON_KEY (la clau pública).
 */
window.FDD_CONFIG = {
  API_URL: "auto",
  AUTH: "supabase",
  SUPABASE_URL: "https://gjvnsuztxiostujuwuxo.supabase.co",
  SUPABASE_ANON_KEY: "sb_publishable_zwEdR_N4W-s8c1_cZldGBA_hgiMrVke",
  EMAIL_DOMAIN: "cat.example"   // per poder entrar amb «nvalls» en lloc de «nvalls@cat.example»
};

(function (c) {
  var u = c.API_URL;
  if (u === "auto") u = /^https?:$/.test(location.protocol) ? location.origin + "/v1" : "";
  window.FDD_API = u ? String(u).replace(/\/+$/, "") : "";
})(window.FDD_CONFIG);
