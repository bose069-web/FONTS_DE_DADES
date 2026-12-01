/* Font de Dades · connexió de la maqueta amb l'API del backend (Bouba).
 *
 * Es carrega després del codi de la maqueta (index.html). Si config.js no dona cap API (FDD_API buit),
 * no fa res i la maqueta funciona sola, amb les dades al navegador.
 *
 * Què va per l'API:
 *   - Inici de sessió (servidor de desenvolupament o Supabase Auth) i /yo.
 *   - Usuaris, departaments, destinataris (alta i baixa), arxius, lots, decisions (aprova / retorna),
 *     crear lots, enviaments i el departament proposat (Confirma / Canvia / Desfés).
 *   - «Desa a la carpeta» i «Envia a revisió» d'un informe de Subministrament: crea l'informe a l'API,
 *     l'exporta en PDF i, si cal, en fa el lot.
 * Què continua a la maqueta (encara no hi ha API o depèn de decisions): Missatgeria, Tauler,
 *   la generació i els canvis de l'informe a la pantalla, Ajustos i l'edició d'usuaris.
 *
 * Com funciona: després de cada acció es torna a llegir tot de l'API i es converteix al format de la maqueta
 * (S.lotes, S.envios, S.destinatarios, S.rutas, USERS, ARCHIVOS, DEPTS). Així les pantalles no canvien.
 */
(function () {
  "use strict";
  const BASE = window.FDD_API;
  if (!BASE) return;
  const CFG = window.FDD_CONFIG || {};
  const HOST = (() => { try { return new URL(BASE, location.href).host; } catch (e) { return BASE; } })();
  const TK = "fdd-api-token";
  let token = "";
  try { token = sessionStorage.getItem(TK) || ""; } catch (e) {}

  const API = window.FDD = { props: {}, n2u: {}, u2n: {}, deps: [], comarcas: [], plantillas: [] };
  const DEF = USERS.map(u => ({ ...u }));     // usuaris de la maqueta: colors i logins
  const sim = I18N.ca.rs_sim, simEs = I18N.es.rs_sim;

  /* ---------- Textos ---------- */
  Object.assign(I18N.ca, {
    demo: `Connectat a l'API · ${HOST}`, ia_local: "dades sintètiques", reset: "Torna a llegir l'API",
    t_reload: "Dades actualitzades des de l'API",
    api_down: `No es pot connectar amb l'API (${HOST}). Arrenca el backend o obre index.html sense servidor per fer servir la maqueta sola.`,
    login_dev: "Servidor de desenvolupament: entra només amb l'usuari, sense contrasenya.",
    login_sb: "Entra amb el correu i la contrasenya del Consorci.",
    login_e: "No s'ha pogut iniciar la sessió. Revisa l'usuari.",
    api_only_sub: "Amb l'API, de moment només es pot desar el Subministrament mensual (és el que fa el backend).",
    api_file: "Arxiu de la carpeta, registrat a l'API.",
    rs_sim: n => n ? sim(n) : "Comparat amb els arxius ja enviats a cada departament",
    t_api_ko: "L'API ha respost amb un error.",
    re_rev: "Torna-ho a revisar",
    re_rev_msg: (f, c) => `Nova versió de ${f} (retornat al lot ${c}).`,
    ret_busy: c => `Aquest arxiu retornat encara consta al lot ${c}. Quan el backend el tregui del lot en retornar-lo, ja es podrà posar en un lot nou.`
  });
  Object.assign(I18N.es, {
    demo: `Conectado a la API · ${HOST}`, ia_local: "datos sintéticos", reset: "Volver a leer la API",
    t_reload: "Datos actualizados desde la API",
    api_down: `No se puede conectar con la API (${HOST}). Arranca el backend o abre index.html sin servidor para usar la maqueta sola.`,
    login_dev: "Servidor de desarrollo: entra solo con el usuario, sin contraseña.",
    login_sb: "Entra con el correo y la contraseña del Consorcio.",
    login_e: "No se ha podido iniciar la sesión. Revisa el usuario.",
    api_only_sub: "Con la API, de momento solo se puede guardar el Subministrament mensual (es lo que hace el backend).",
    api_file: "Archivo de la carpeta, registrado en la API.",
    rs_sim: n => n ? simEs(n) : "Comparado con los archivos ya enviados a cada departamento",
    t_api_ko: "La API ha respondido con un error.",
    re_rev: "Volver a revisar",
    re_rev_msg: (f, c) => `Nueva versión de ${f} (devuelto en el lote ${c}).`,
    ret_busy: c => `Este archivo devuelto todavía consta en el lote ${c}. Cuando el backend lo saque del lote al devolverlo, ya se podrá poner en un lote nuevo.`
  });

  /* ---------- Crides ---------- */
  class ErrorApi extends Error {}
  async function call(method, path, body) {
    let r;
    try {
      r = await fetch(BASE + path, {
        method, headers: { "Content-Type": "application/json", ...(token ? { Authorization: "Bearer " + token } : {}) },
        body: body === undefined ? undefined : JSON.stringify(body)
      });
    } catch (e) { throw new ErrorApi(t("api_down")); }
    if (r.status === 204) return null;
    const data = await r.json().catch(() => null);
    if (!r.ok) {
      const msg = data && (LANG === "es" ? data.mensaje || data.missatge : data.missatge || data.mensaje);
      const camps = data && data.campos ? " " + Object.values(data.campos).join(" ") : "";
      // Sense cos JSON de l'API (p. ex. un servidor estàtic sense backend): no hi ha API en aquesta adreça
      const err = new ErrorApi(data ? (msg || t("t_api_ko")) + camps + (data.detalle ? ` (${data.detalle})` : "") : t("api_down"));
      err.status = r.status; err.codigo = data && data.codigo;
      if (r.status === 401 && path !== "/dev/token") sortir();
      throw err;
    }
    return data;
  }
  let ocupat = false;
  async function run(fn, onErr) {
    if (ocupat) return;
    ocupat = true; document.body.style.cursor = "progress";
    try { await fn(); }
    catch (e) { console.warn(e); onErr ? onErr(e) : toast(e.message || t("t_api_ko"), true); }
    finally { ocupat = false; document.body.style.cursor = ""; }
  }
  function sortir() {
    token = ""; try { sessionStorage.removeItem(TK); } catch (e) {}
    S.user = null; save();
  }

  /* ---------- Sessió ---------- */
  async function login(usuari, contrasenya) {
    const v = (usuari || "").trim().toLowerCase();
    if (!v) throw new ErrorApi(t("login_e"));
    if ((CFG.AUTH || "dev") === "supabase") {
      const email = v.includes("@") ? v : `${v}@${CFG.EMAIL_DOMAIN || "cat.example"}`;
      let r;
      try {
        r = await fetch(String(CFG.SUPABASE_URL).replace(/\/+$/, "") + "/auth/v1/token?grant_type=password", {
          method: "POST", headers: { "Content-Type": "application/json", apikey: CFG.SUPABASE_ANON_KEY },
          body: JSON.stringify({ email, password: contrasenya || "" })
        });
      } catch (e) { throw new ErrorApi(t("api_down")); }
      const d = await r.json().catch(() => ({}));
      if (!r.ok || !d.access_token) throw new ErrorApi(d.error_description || d.msg || t("login_e"));
      token = d.access_token;
    } else {
      token = (await call("POST", "/dev/token", { login: v })).access_token;
    }
    try { sessionStorage.setItem(TK, token); } catch (e) {}
    await carrega();
  }

  /* ---------- Conversió API → maqueta ---------- */
  const n = uuid => API.u2n[uuid];
  const TIPUS_UI = { consorciado: "Ayuntamiento", sanidad: "Autoridad sanitaria", direccion: "Interno" };
  const TIPUS_API = { "Ayuntamiento": "consorciado", "Autoridad sanitaria": "sanidad", "Interno": "direccion" };
  Object.assign(I18N.ca.dtype, { junta: "Junta", asamblea: "Assemblea", aca: "ACA", otro: "Altres" });
  Object.assign(I18N.es.dtype || (I18N.es.dtype = {}), { junta: "Junta", asamblea: "Asamblea", aca: "ACA", otro: "Otros" });

  function usuaris(llista) {
    API.n2u = {}; API.u2n = {};
    USERS.length = 0;
    llista.forEach((a, i) => {
      const d = DEF.find(x => x.nombre === a.nombre);
      const login = (a.email || "").split("@")[0] || (d && d.login) || "";
      const r = new Set(a.roles || []);
      const id = d ? d.id : 100 + i;
      const dep = a.departamento || (API.deps.find(x => x.id === a.departamento_id) || {}).nombre || "";
      USERS.push({ id, uuid: a.id, nombre: a.nombre, login, dept: dep,
        rol: r.has("admin") ? "r_adm" : r.has("revisor") && !r.has("redactor") ? "r_rev" : "r_red",
        redactor: r.has("redactor"), revisor: r.has("revisor"), admin: r.has("admin"),
        c: d ? d.c : ["c2", "c3", "c4", "c5", "c6"][i % 5], extra: !["nvalls", "cmas", "lsoler"].includes(login) });
      API.n2u[id] = a.id; API.u2n[a.id] = id;
    });
  }
  function plantillaDe(nom) {
    const pre = (nom || "").split("_")[0].toLowerCase();
    return API.plantillas.find(p => p.nombre.toLowerCase().startsWith(pre));
  }
  function arxiu(a) {
    const p = plantillaDe(a.nombre_archivo);
    const fecha = a.periodo ? dmy(a.periodo) : "";
    const sector = p && typeof GSEC !== "undefined" ? (GSEC[p.departamento] || "") : "";
    return { id: a.id, api: a, nombre: a.nombre_archivo,
      texto: `${a.nombre_archivo}\n${p ? p.nombre : ""}${fecha ? " · " + fecha : ""}\n${t("api_file")}`,
      ia: { tipo_informe: p ? p.nombre : (a.tipo_documento || "—"), sector, zona: a.comarca ? a.comarca.nombre : "",
            fecha, datos: [], resumen: "", alertas: [] } };
  }
  function proposta(p) {
    API.props[p.archivo_id] = p;
    S.rutas ||= {};
    if (p.estado !== "propuesto" && p.departamento_final) {
      S.rutas[p.archivo_id] = { d: p.departamento_final.nombre, s: p.propuesta ? p.propuesta.departamento.nombre : p.departamento_final.nombre,
        p: p.propuesta ? p.propuesta.puntuacion : 0, by: n(p.confirmado_por && p.confirmado_por.id), ts: p.confirmado_en };
    } else delete S.rutas[p.archivo_id];
  }

  async function carrega() {
    const [yo, us, deps, coms, plants, dests, files, lots, envs] = await Promise.all([
      call("GET", "/yo"), call("GET", "/usuarios"), call("GET", "/departamentos"), call("GET", "/comarcas"),
      call("GET", "/plantillas"), call("GET", "/destinatarios"), call("GET", "/archivos"), call("GET", "/lotes"), call("GET", "/envios")]);
    API.deps = deps; API.comarcas = coms; API.plantillas = plants;
    DEPTS.length = 0; DEPTS.push(...deps.map(d => d.nombre));
    if (!us.some(u => u.id === yo.id)) us.push(yo);
    usuaris(us);

    const lotsC = await Promise.all(lots.filter(l => l.estado !== "anulado").map(l => call("GET", "/lotes/" + l.id)));
    const fitxers = new Map(files.map(a => [a.id, a]));
    lotsC.forEach(l => l.items.forEach(it => it.archivo && !fitxers.has(it.archivo.id) && fitxers.set(it.archivo.id, it.archivo)));
    envs.forEach(e => e.archivos.forEach(a => fitxers.has(a.id) || fitxers.set(a.id, a)));
    ARCHIVOS.length = 0; ARCHIVOS.push(...[...fitxers.values()].sort((a, b) => a.id - b.id).map(arxiu));

    S.lotes = lotsC.sort((a, b) => a.id - b.id).map(l => ({
      id: l.id, codigo: l.codigo, redactor: n(l.redactor.id), revisor: n(l.revisor.id), fecha: dmy(l.creado_en), msg: l.mensaje || "",
      items: l.items.filter(it => it.archivo).map(it => ({ archivo: it.archivo.id, decision: it.decision, comentario: it.comentario || "",
        fecha: it.decidido_en ? dmy(it.decidido_en) : "", added: it.anadido_en })) }));
    S.envios = envs.sort((a, b) => a.id - b.id).map(e => ({
      id: e.id, codigo: e.codigo, lote: e.lote.id, archivos: e.archivos.map(a => a.id),
      destinatarios: e.destinatarios.map(d => d.destinatario.id), fecha: dmyhm(e.fecha), ts: e.fecha, estado: "enviado", depts: {} }));
    S.destinatarios = dests.filter(d => d.activo).map(d => ({ id: d.id, nombre: d.nombre, tipo: TIPUS_UI[d.tipo] || d.tipo, email: d.email }));

    // Departament proposat: arxius aprovats per enviar (per lot) i els ja enviats (historial)
    API.props = {}; S.rutas = {};
    const perEnviar = lotsC.filter(l => l.items.some(it => it.decision === "aprobado" && !it.enviado));
    const props = (await Promise.all(perEnviar.map(l => call("GET", `/lotes/${l.id}/departamentos-propuestos`).catch(() => [])))).flat();
    props.forEach(proposta);
    const enviats = [...new Set(S.envios.flatMap(e => e.archivos))];
    const hist = await Promise.all(enviats.map(a => call("GET", `/archivos/${a}/departamento-propuesto`).catch(() => null)));
    hist.filter(Boolean).forEach(p => {
      if (!p.departamento_final) return;
      S.envios.filter(e => e.archivos.includes(p.archivo_id)).forEach(e => {
        e.depts[p.archivo_id] = { d: p.departamento_final.nombre, s: p.propuesta ? p.propuesta.departamento.nombre : p.departamento_final.nombre };
      });
    });

    S.user = n(yo.id); S.gen = []; S.exports = []; S.usuarios = []; S.uover = {};
    save();
  }
  async function refresca(dest) {
    await carrega(); refreshShell();
    if (dest) go(dest); else route();
  }

  /* ---------- Pantalles i accions ---------- */
  const vLoginM = vLogin;
  vLogin = function () {
    vLoginM();
    const dev = (CFG.AUTH || "dev") !== "supabase";
    const f = $("#lg"); if (!f) return;
    const nota = document.createElement("p");
    nota.className = "note info"; nota.style.margin = "0 0 18px";
    nota.textContent = dev ? t("login_dev") : t("login_sb");
    f.querySelector(".field").before(nota);
    if (dev) $("#lp").closest(".field").hidden = true;
    else $("#lu").placeholder = `nvalls@${CFG.EMAIL_DOMAIN || "cat.example"}`;
    const entra = (u, p) => run(async () => { await login(u, p); go("#inicio"); toast(t("t_hello", me().nombre)); },
      e => { const er = $("#le"); if (er) { er.textContent = e.message; er.hidden = false; } else toast(e.message, true); });
    f.onsubmit = e => { e.preventDefault(); entra($("#lu").value, $("#lp").value); };
    document.querySelectorAll("[data-as]").forEach(b => b.onclick = () => {
      const u = USERS.find(x => x.id === +b.dataset.as) || DEF.find(x => x.id === +b.dataset.as);
      if (dev) entra(u.login);
      else { $("#lu").value = u.login; $("#lp").focus(); }
    });
  };

  // Aprova (el revisor, dins del lot)
  document.addEventListener("click", e => {
    const b = e.target.closest("#view [data-ap]"); const m = /^#lote\/(\d+)/.exec(CUR);
    if (!b || !m) return;
    e.stopPropagation(); e.preventDefault();
    run(async () => {
      await call("PUT", `/lotes/${m[1]}/archivos/${b.dataset.ap}/decision`, { decision: "aprobado" });
      await refresca(); toast(t("t_apr"));
    });
  }, true);

  // Tanca la sessió i «Torna a llegir l'API»
  document.addEventListener("click", e => {
    if (e.target.closest("#logout")) { token = ""; try { sessionStorage.removeItem(TK); } catch (_) {} }
    if (e.target.closest("#reset")) {
      e.stopPropagation(); e.preventDefault();
      run(async () => { await refresca(); toast(t("t_reload")); });
    }
  }, true);

  retornar = function (l, aid, after) {
    const it = l.items.find(i => i.archivo === aid);
    dialog(`<h2>${esc(t("ret_t"))}</h2><p style="margin-top:0">${esc(arch(aid).nombre)}</p>
      <div class="field"><label for="cm">${esc(t("ret_l"))}</label><textarea id="cm" placeholder="${esc(t("ret_ph"))}">${esc(it ? it.comentario : "")}</textarea><span class="err" id="ce" hidden>${esc(t("ret_e"))}</span></div>
      <div class="actions"><button class="btn" type="button" data-close>${esc(t("cancel"))}</button><button class="btn ko on" type="button" id="ok">${esc(t("ret"))}</button></div>`,
    d => {
      $("#cm", d).focus();
      $("#ok", d).onclick = () => {
        const v = $("#cm", d).value.trim();
        if (!v) { $("#ce", d).hidden = false; $("#cm", d).focus(); return; }
        run(async () => {
          await call("PUT", `/lotes/${l.id}/archivos/${aid}/decision`, { decision: "retornado", comentario: v });
          d.close(); await carrega(); refreshShell(); (after || (() => vLote(l.id)))(); toast(t("t_ret"));
        });
      };
    });
  };

  crearLote = function () {
    const u = me(), revs = USERS.filter(x => x.revisor && x.id !== u.id), ids = [...sel];
    dialog(`<h2>${esc(t("new_lot"))}</h2>
      <div class="checks" style="margin-bottom:16px">${ids.map(i => `<label>${ftIcon(arch(i))}<span>${esc(arch(i).nombre)}<small>${esc(arch(i).ia.tipo_informe)}</small></span></label>`).join("")}</div>
      <div class="field"><label for="rv">${esc(t("rev"))}</label><select id="rv">${revs.map(r => `<option value="${r.id}">${esc(r.nombre)}</option>`).join("")}</select>
      <small>${esc(t("no_self", u.nombre))}</small></div>
      <div class="field"><label for="mm">${esc(t("msg_rev"))} <small>${esc(t("optional"))}</small></label><textarea id="mm" placeholder="${esc(t("msg_rev_ph"))}"></textarea></div>
      <div class="actions"><button class="btn" type="button" data-close>${esc(t("cancel"))}</button><button class="btn solid" type="button" id="ok">${esc(t("mk"))}</button></div>`,
    d => {
      $("#ok", d).onclick = () => run(async () => {
        const r = +$("#rv", d).value;
        let l;
        try {
          l = await call("POST", "/lotes", { archivos_ids: ids, revisor_id: API.n2u[r], mensaje: $("#mm", d).value.trim() || null });
        } catch (e) {
          // Decisió amb Bouba (opció 2): en retornar un arxiu, el backend el treu del lot.
          // Mentre el backend no ho faci, l'API respon ARCHIVO_EN_OTRO_LOTE: ho expliquem en lloc de l'error genèric.
          const ret = e.codigo === "ARCHIVO_EN_OTRO_LOTE" && ids.map(i => lotItem(arch(i))).find(x => x && x.it.decision === "retornado");
          if (ret) throw new ErrorApi(t("ret_busy", ret.l.codigo));
          throw e;
        }
        sel.clear(); d.close(); await refresca("#lote/" + l.id); toast(t("lot_ok", l.codigo, uname(r)));
      });
    });
  };

  prepararEnvio = function (l, aids, after) {
    const CHK = new Set(aids);
    dialog(`<h2>${esc(t("env_t", l.codigo))}</h2>
      <p class="note info" style="margin:0 0 16px">${esc(t("env_n"))} ${esc(t("pe_l"))}</p>
      <div class="field"><span>${esc(t("env_f"))}</span><div class="efiles" id="efs"></div><span class="err" id="er" hidden>${esc(t("rs_need_d"))}</span></div>
      <div class="field"><span>${esc(t("env_d"))}</span><div class="checks">${S.destinatarios.map(x => `<label><input type="checkbox" name="ed" value="${x.id}"> <span>${esc(x.nombre)}<small>${esc(dtype(x.tipo))} · ${esc(x.email)}</small></span></label>`).join("")}</div>
      <span class="err" id="ee" hidden>${esc(t("env_e"))}</span></div>
      <div class="actions"><button class="btn" type="button" data-close>${esc(t("cancel"))}</button><button class="btn solid" type="button" id="ok">${esc(t("send"))}</button></div>`,
    d => {
      const files = () => {
        const box = $("#efs", d);
        box.innerHTML = aids.map(a => { const x = arch(a); return `<div class="efile"><label><input type="checkbox" name="ea" value="${a}" ${CHK.has(a) ? "checked" : ""}> <span>${esc(x.nombre)}<small>${esc(x.ia.tipo_informe)}</small></span></label>${sugBox(x, l)}</div>`; }).join("");
        box.querySelectorAll("[name=ea]").forEach(c => c.onchange = () => { c.checked ? CHK.add(+c.value) : CHK.delete(+c.value); });
        bindSug(box, () => { $("#er", d).hidden = true; files(); });
      };
      files();
      $("#ok", d).onclick = () => {
        const A = [...CHK], D = [...d.querySelectorAll("[name=ed]:checked")].map(x => +x.value);
        if (!A.length || !D.length) { $("#ee", d).hidden = false; return; }
        if (A.some(x => !rutaDe(x))) { $("#er", d).hidden = false; return; }
        run(async () => {
          await call("POST", "/envios", { lote_id: l.id, archivos_ids: A, destinatarios_ids: D });
          RS_EDIT = null; d.close(); await carrega(); refreshShell(); (after || (() => vLote(l.id)))(); toast(t("t_env", A.length, D.length));
        });
      };
    });
  };

  // Departament proposat: el dona el servei de Bouba
  sugDept = function (a) {
    const p = API.props[a.id];
    if (!p || !p.propuesta) return { none: true, d: "", alt: "", p: 0, n: 0 };
    return { d: p.propuesta.departamento.nombre, alt: p.alternativa ? p.alternativa.departamento.nombre : "—",
      p: Math.round(p.propuesta.puntuacion), n: 0, low: p.confianza_baja };
  };
  bindSug = function (root, redraw) {
    const decideix = (id, dep) => run(async () => {
      const r = await call("POST", `/archivos/${id}/departamento-propuesto/confirmar`, dep ? { departamento_id: dep } : {});
      proposta(r); RS_EDIT = null; save(); redraw();
      toast(r.estado === "corregido" ? t("t_rchg", r.departamento_final.nombre) : t("t_rok", r.departamento_final.nombre));
    });
    root.querySelectorAll("[data-rok]").forEach(b => b.onclick = () => decideix(+b.dataset.rok));
    root.querySelectorAll("[data-rchg]").forEach(b => b.onclick = () => { RS_EDIT = +b.dataset.rchg; redraw(); const s = document.getElementById("rsel" + RS_EDIT); s && s.focus(); });
    root.querySelectorAll("[data-rcancel]").forEach(b => b.onclick = () => { const id = RS_EDIT; RS_EDIT = null; redraw(); const x = document.querySelector(`[data-rchg="${id}"]`); x && x.focus(); });
    root.querySelectorAll("[data-rsave]").forEach(b => b.onclick = () => {
      const id = +b.dataset.rsave, nom = document.getElementById("rsel" + id).value;
      const dep = API.deps.find(x => x.nombre === nom);
      decideix(id, dep && dep.id);
    });
    root.querySelectorAll("[data-rundo]").forEach(b => b.onclick = () => run(async () => {
      const id = +b.dataset.rundo;
      proposta(await call("POST", `/archivos/${id}/departamento-propuesto/deshacer`));
      save(); redraw(); const x = document.querySelector(`[data-rok="${id}"],[data-rchg="${id}"]`); x && x.focus();
    }));
  };

  // Lot: un arxiu retornat surt del lot (opció 2 amb Bouba). La redactora el torna a revisar en un lot nou,
  // amb el mateix revisor i un missatge que diu de quin lot ve.
  const vLoteM = vLote;
  vLote = function (id) {
    vLoteM(id);
    const l = S.lotes.find(x => x.id === id), u = me();
    if (!l || !u || l.redactor !== u.id) return;
    l.items.filter(it => it.decision === "retornado").forEach(it => {
      const a = arch(it.archivo), li = a && lotItem(a);
      if (!li || li.l.id !== l.id) return;                       // ja és en un lot més nou
      const btn = $("#view").querySelector(`.ritem [data-ver="${a.id}"]`);
      const right = btn && btn.closest(".ritem").querySelector(".right");
      if (!right || right.querySelector("[data-rerev]")) return;
      right.insertAdjacentHTML("beforeend", `<button class="btn sm" type="button" data-rerev="${a.id}">${esc(t("re_rev"))}</button>`);
    });
    $("#view").querySelectorAll("[data-rerev]").forEach(b => b.onclick = () => {
      const a = arch(+b.dataset.rerev);
      sel.clear(); sel.add(a.id); crearLote();
      const d = $("#dlg"), rv = $("#rv", d), mm = $("#mm", d);
      if (rv && [...rv.options].some(o => +o.value === l.revisor)) rv.value = l.revisor;
      if (mm) mm.value = t("re_rev_msg", a.nombre, l.codigo);
    });
  };

  // Tauler: els companys d'equip de la maqueta no són a l'API. Mentre es dibuixa el Tauler es fan servir
  // els noms de la maqueta, perquè no surti «—» (el Tauler encara no va per l'API).
  const vTaulerM = vTauler;
  vTauler = function () {
    const extra = DEF.filter(d => !USERS.some(x => x.id === d.id));
    USERS.push(...extra);
    try { vTaulerM(); } finally { extra.forEach(x => { const k = USERS.indexOf(x); if (k >= 0) USERS.splice(k, 1); }); }
  };

  // Destinataris (admin): alta i baixa a l'API
  const vDestM = vDestinatarios;
  vDestinatarios = function () {
    vDestM();
    const fd = $("#fd"); if (!fd) return;
    fd.onsubmit = e => {
      e.preventDefault();
      const nom = $("#dn").value.trim(), m = $("#dm").value.trim();
      if (!nom || !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(m)) { $("#de").hidden = false; return; }
      run(async () => { await call("POST", "/destinatarios", { nombre: nom, tipo: TIPUS_API[$("#dt").value] || "otro", email: m }); await refresca(); toast(t("t_add")); });
    };
    $("#view").querySelectorAll("[data-del]").forEach(b => b.onclick = () => run(async () => {
      await call("DELETE", "/destinatarios/" + b.dataset.del); await refresca(); toast(t("t_del"));
    }));
  };

  // Informe → carpeta (i lot). El backend de moment només fa el Subministrament mensual (MVP del 17/11).
  function parametres(i) {
    const c = cfgOf(i), ms = c.per === "a2025" ? null : meses(c);
    const fi = (y, m) => new Date(Date.UTC(y, m + 1, 0)).toISOString().slice(0, 10);
    const p = ms ? { periodo_inicio: `2026-${String(ms[0] + 1).padStart(2, "0")}-01`, periodo_fin: fi(2026, ms[ms.length - 1]) }
                 : { periodo_inicio: "2025-01-01", periodo_fin: "2025-12-31" };
    p.agrupacion = { comarca: "comarca", tipus: "tipo_consorciado", punt: "punto_entrega", mes: "mes" }[c.agrupa] || "comarca";
    p.filtros = {};
    if (c.tipo === "mun") p.filtros.tipo_consorciado = "municipio";
    if (c.tipo === "ind") p.filtros.tipo_consorciado = "industria";
    if (typeof COM !== "undefined" && c.com && c.com.length && c.com.length < COM.length) {
      const ids = c.com.map(k => (API.comarcas.find(x => x.nombre === k || x.codigo === k) || {}).id).filter(Boolean);
      if (ids.length) p.filtros.comarcas_ids = ids;
    }
    return p;
  }
  desar = function (i) {
    if (i.pend) { toast(t("e_pend_first"), true); return; }
    const sub = API.plantillas.find(p => p.codigo === "subministrament");
    if (i.kind !== "dades" || !sub) { toast(t("api_only_sub"), true); return; }
    const u = me(), revs = USERS.filter(x => x.revisor && x.id !== u.id);
    let mode = "lot";
    dialog(`<h2>${esc(t("to_rev_t"))}</h2><p style="margin-top:0">${esc(titulo(i))} · v${vnum(i)}</p>
      <div class="field"><span>${esc(t("sv_what"))}</span><div class="checks">${[["lot", t("sv_lot"), t("sv_lot_s")], ["only", t("sv_only"), t("sv_only_s")]].map(([k, lb, sm]) => `<label><input type="radio" name="svm" value="${k}" ${k === mode ? "checked" : ""}> <span>${esc(lb)}<small>${esc(sm)}</small></span></label>`).join("")}</div></div>
      <div class="field" id="svlot"><label for="rv">${esc(t("rev"))}</label><select id="rv">${revs.map(r => `<option value="${r.id}">${esc(r.nombre)} · ${esc(r.dept)}</option>`).join("")}</select><small>${esc(t("no_self", u.nombre))}</small></div>
      <div class="field" id="svmsg"><label for="mm">${esc(t("msg_rev"))} <small>${esc(t("optional"))}</small></label><textarea id="mm" placeholder="${esc(t("msg_rev_ph"))}"></textarea></div>
      <div class="actions"><button class="btn" type="button" data-close>${esc(t("cancel"))}</button><button class="btn solid" type="button" id="ok"></button></div>`,
    d => {
      const up = () => { mode = d.querySelector("[name=svm]:checked").value; $("#svlot", d).hidden = mode !== "lot"; $("#svmsg", d).hidden = mode !== "lot"; $("#ok", d).textContent = t("sv_ok_" + mode); };
      d.querySelectorAll("[name=svm]").forEach(r => r.onchange = up); up();
      $("#ok", d).onclick = () => run(async () => {
        const inf = await call("POST", "/informes", { plantilla_id: sub.id, parametros: parametres(i) });
        const ex = await call("POST", `/informes/${inf.id}/exportaciones`, { formato: "pdf" });
        const nom = (await call("GET", "/archivos/" + ex.archivo_id)).nombre_archivo;
        let dest = "#archivos", msg = t("t_saved", nom);
        if (mode === "lot") {
          const r = +$("#rv", d).value;
          const l = await call("POST", "/lotes", { archivos_ids: [ex.archivo_id], revisor_id: API.n2u[r], mensaje: $("#mm", d).value.trim() || null });
          dest = "#lote/" + l.id; msg = t("lot_ok", l.codigo, uname(r));
        }
        hist(i, "folder"); d.close(); await refresca(dest); toast(msg);
      });
    });
  };

  /* ---------- Arrencada ---------- */
  (async function arrenca() {
    if (!token) { S.user = null; route(); return; }
    await run(async () => { await carrega(); }, e => { if (e.status !== 401) toast(e.message, true); sortir(); });
    if (!me()) S.user = null;
    route();
  })();
})();
