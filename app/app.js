"use strict";

const CFG = window.REZEPT_CONFIG;
const KAT_NAMEN = {
  gang: "Gang", kueche: "Küche", ernaehrung: "Ernährung", aufwand: "Aufwand",
  saison: "Saison", hauptzutat: "Hauptzutat", geraet: "Zubereitung",
};
const AUFWAND_TEXT = { schnell: "schnell (bis 30 Min.)", mittel: "mittel (30–60 Min.)", aufwendig: "aufwendig (über 60 Min.)" };

const state = {
  rezepte: [],
  kategorien: {},
  suche: "",
  filter: JSON.parse(localStorage.getItem("filter") || "{}"),
  sortierung: localStorage.getItem("sortierung") || "az",
  einkauf: JSON.parse(localStorage.getItem("einkauf") || "[]"),
  portionen: JSON.parse(localStorage.getItem("portionen") || "{}"),
};

const $ = (s, el = document) => el.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const norm = (s) => String(s ?? "").toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/ß/g, "ss");
const alsListe = (v) => (Array.isArray(v) ? v : v ? [v] : []);
const speichern = () => {
  localStorage.setItem("filter", JSON.stringify(state.filter));
  localStorage.setItem("sortierung", state.sortierung);
  localStorage.setItem("einkauf", JSON.stringify(state.einkauf));
  localStorage.setItem("portionen", JSON.stringify(state.portionen));
};

// ------------------------------------------------------------ Laden
async function laden() {
  try {
    const res = await fetch("rezepte.json", { cache: "no-cache" });
    const daten = await res.json();
    state.kategorien = daten.kategorien;
    state.rezepte = daten.rezepte.map((r) => ({
      ...r,
      _suche: norm([r.title, ...alsListe(r.tags), ...Object.keys(KAT_NAMEN).flatMap((k) => alsListe(r[k])),
        ...(r.zutaten || []).map((z) => z.name), r.notizen].join(" ")),
    }));
  } catch (e) {
    $("#inhalt").innerHTML = `<p class="leer">Rezepte konnten nicht geladen werden.<br><small>${esc(e.message)}</small></p>`;
    return;
  }
  baueFilter();
  route();
}

// ------------------------------------------------------------ Routing
window.addEventListener("hashchange", route);
function route() {
  const h = location.hash.slice(1) || "/";
  const tab = h.startsWith("/r/") ? "rezept" : h.startsWith("/einkauf") ? "einkauf" : h.startsWith("/neu") ? "neu" : "liste";
  document.querySelectorAll(".tabs a").forEach((a) => a.classList.toggle("aktiv", a.dataset.tab === tab));
  $("#suchleiste").hidden = tab !== "liste";
  aktualisiereBadges();
  if (tab === "rezept") return zeigeRezept(decodeURIComponent(h.slice(3)));
  if (tab === "einkauf") return zeigeEinkauf();
  if (tab === "neu") return zeigeNeu(new URLSearchParams(h.split("?")[1] || ""));
  zeigeListe();
}

// ------------------------------------------------------------ Liste
function gefiltert() {
  const woerter = norm(state.suche).split(/\s+/).filter(Boolean);
  let liste = state.rezepte.filter((r) => woerter.every((w) => r._suche.includes(w)));
  for (const [kat, werte] of Object.entries(state.filter)) {
    if (!werte.length) continue;
    liste = liste.filter((r) => alsListe(r[kat]).some((v) => werte.includes(v)));
  }
  const s = state.sortierung;
  liste.sort((a, b) =>
    s === "neu" ? String(b.hinzugefuegt || "").localeCompare(String(a.hinzugefuegt || "")) :
    s === "zeit" ? (a.zeit_gesamt || 999) - (b.zeit_gesamt || 999) :
    a.title.localeCompare(b.title, "de"));
  return liste;
}

function zeigeListe() {
  const liste = gefiltert();
  const aktiv = Object.entries(state.filter).flatMap(([k, ws]) => ws.map((w) => [k, w]));
  $("#inhalt").innerHTML = `
    ${aktiv.length ? `<div class="aktive-filter">${aktiv.map(([k, w]) =>
      `<button class="chip an" data-weg="${esc(k)}|${esc(w)}">${esc(w)} ✕</button>`).join("")}</div>` : ""}
    <p class="anzahl">${liste.length} von ${state.rezepte.length} Rezepten
      ${liste.length ? `<button class="knopf-link" id="zufall">🎲 Zufall</button>` : ""}</p>
    <ul class="karten">${liste.map(karte).join("")}</ul>
    ${liste.length ? "" : `<p class="leer">Nichts gefunden.</p>`}`;
  $("#inhalt").querySelectorAll("[data-weg]").forEach((b) => b.onclick = () => {
    const [k, w] = b.dataset.weg.split("|");
    state.filter[k] = state.filter[k].filter((x) => x !== w);
    speichern(); baueFilter(); zeigeListe();
  });
  const z = $("#zufall");
  if (z) z.onclick = () => { location.hash = "#/r/" + liste[Math.floor(Math.random() * liste.length)].id; };
}

function karte(r) {
  const bild = r.bilder && r.bilder[0];
  const info = [r.gang, r.zeit_gesamt ? `${r.zeit_gesamt} Min.` : AUFWAND_TEXT[r.aufwand] && r.aufwand,
    alsListe(r.ernaehrung).includes("vegan") ? "vegan" : alsListe(r.ernaehrung).includes("vegetarisch") ? "veggie" : null]
    .filter(Boolean).join(" · ");
  return `<li><a class="karte" href="#/r/${encodeURIComponent(r.id)}">
    ${bild ? `<img loading="lazy" src="${esc(bild)}" alt="">` : `<div class="kein-bild">🍽️</div>`}
    <div><strong>${esc(r.title)}</strong>${r.pruefen ? ` <span class="pruefen" title="${esc(r.pruefen_grund || "bitte prüfen")}">prüfen</span>` : ""}
    <small>${esc(info)}</small></div></a></li>`;
}

// ------------------------------------------------------------ Filter
function baueFilter() {
  const zaehl = {};
  for (const r of state.rezepte) for (const k of Object.keys(KAT_NAMEN)) for (const v of alsListe(r[k])) {
    zaehl[k] = zaehl[k] || {}; zaehl[k][v] = (zaehl[k][v] || 0) + 1;
  }
  $("#filter-gruppen").innerHTML = Object.entries(KAT_NAMEN).map(([k, name]) => {
    const werte = (state.kategorien[k] || []).filter((v) => zaehl[k]?.[v]);
    if (!werte.length) return "";
    return `<fieldset><legend>${name}</legend>${werte.map((v) => {
      const an = (state.filter[k] || []).includes(v);
      return `<button type="button" class="chip${an ? " an" : ""}" data-k="${esc(k)}" data-v="${esc(v)}">${esc(k === "aufwand" ? AUFWAND_TEXT[v] : v)} <small>${zaehl[k][v]}</small></button>`;
    }).join("")}</fieldset>`;
  }).join("");
  $("#filter-gruppen").querySelectorAll(".chip").forEach((b) => b.onclick = () => {
    const { k, v } = b.dataset;
    const ws = state.filter[k] || [];
    state.filter[k] = ws.includes(v) ? ws.filter((x) => x !== v) : [...ws, v];
    b.classList.toggle("an");
    speichern(); aktualisiereBadges(); zeigeListe();
  });
  $("#sortierung").value = state.sortierung;
  aktualisiereBadges();
}

$("#filter-knopf").onclick = () => $("#filter-dialog").showModal();
$("#filter-reset").onclick = () => { state.filter = {}; speichern(); baueFilter(); zeigeListe(); };
$("#sortierung").onchange = (e) => { state.sortierung = e.target.value; speichern(); zeigeListe(); };
let suchTimer;
$("#suche").addEventListener("input", (e) => {
  clearTimeout(suchTimer);
  suchTimer = setTimeout(() => { state.suche = e.target.value; zeigeListe(); }, 120);
});

function aktualisiereBadges() {
  const nf = Object.values(state.filter).reduce((s, w) => s + w.length, 0);
  const fb = $("#filter-zahl"); fb.hidden = !nf; fb.textContent = nf;
  const offen = state.einkauf.filter((e) => !e.erledigt).length;
  const eb = $("#einkauf-zahl"); eb.hidden = !offen; eb.textContent = offen;
}

// ------------------------------------------------------------ Mengen
const BRUCH = [[0.125, "⅛"], [0.25, "¼"], [1 / 3, "⅓"], [0.5, "½"], [2 / 3, "⅔"], [0.75, "¾"]];
function formatMenge(x, einheit) {
  if (x == null) return "";
  const grob = ["g", "ml", "Gramm"].includes(einheit);
  if (grob && x >= 50) return String(Math.round(x / 5) * 5);
  if (grob || ["kg", "l", "Liter", "Kilo", "cm"].includes(einheit)) {
    return (Math.round(x * 100) / 100).toLocaleString("de-DE");
  }
  const ganz = Math.floor(x + 0.0001), rest = x - ganz;
  if (rest < 0.06) return String(ganz || (x > 0 ? "<¼" : 0));
  if (rest > 0.94) return String(ganz + 1);
  const [, b] = BRUCH.reduce((best, cur) => (Math.abs(cur[0] - rest) < Math.abs(best[0] - rest) ? cur : best));
  return (ganz ? ganz : "") + b;
}
function mengeText(z, faktor) {
  if (z.menge == null) return "";
  const a = formatMenge(z.menge * faktor, z.einheit);
  const b = z.bis != null ? "–" + formatMenge(z.bis * faktor, z.einheit) : "";
  return `${a}${b}${z.einheit ? " " + z.einheit : ""}`;
}

// ------------------------------------------------------------ Rezept
function zeigeRezept(id) {
  const r = state.rezepte.find((x) => x.id === id);
  if (!r) { $("#inhalt").innerHTML = `<p class="leer">Rezept nicht gefunden. <a href="#/">Zur Übersicht</a></p>`; return; }
  const basis = r.portionen || 1;
  let portionen = state.portionen[id] || basis;

  const meta = Object.keys(KAT_NAMEN).flatMap((k) => alsListe(r[k]).map((v) =>
    `<a class="chip" href="#/" data-k="${esc(k)}" data-v="${esc(v)}">${esc(k === "aufwand" ? AUFWAND_TEXT[v] || v : v)}</a>`)).join("");
  const zeiten = [r.zeit_vorbereitung && `Vorbereitung ${r.zeit_vorbereitung} Min.`, r.zeit_gesamt && `Gesamt ${r.zeit_gesamt} Min.`].filter(Boolean).join(" · ");
  const bearbeiten = `https://github.com/${CFG.repo}/edit/${CFG.branch}/${r.datei}`;

  $("#inhalt").innerHTML = `
    <article class="rezept">
      <a href="#/" class="zurueck" onclick="if(history.length>1){history.back();return false}">← Übersicht</a>
      <h1>${esc(r.title)}</h1>
      ${r.pruefen ? `<p class="hinweis">⚠️ ${esc(r.pruefen_grund || "Dieses Rezept sollte noch geprüft werden.")}</p>` : ""}
      <div class="chips">${meta}</div>
      ${zeiten ? `<p class="zeiten">⏱ ${esc(zeiten)}</p>` : ""}
      ${r.bilder?.length ? `<div class="galerie">${r.bilder.map((b) => `<img loading="lazy" src="${esc(b)}" alt="" data-gross="${esc(b)}">`).join("")}</div>` : ""}

      <section>
        <div class="zutaten-kopf">
          <h2>Zutaten</h2>
          <div class="portionen">
            <button type="button" id="weniger" aria-label="weniger">−</button>
            <span><b id="portionen">${portionen}</b> ${esc(r.portionen_einheit || (portionen === 1 ? "Portion" : "Portionen"))}</span>
            <button type="button" id="mehr" aria-label="mehr">+</button>
          </div>
        </div>
        <ul class="zutaten" id="zutaten"></ul>
        ${r.zutaten?.length ? `<button type="button" class="knopf" id="auf-liste">🛒 Auf die Einkaufsliste</button>` : ""}
      </section>

      <section>
        <h2>Zubereitung</h2>
        <ol class="schritte">${(r.schritte || []).map((s) => `<li>${esc(s)}</li>`).join("")}</ol>
      </section>

      ${r.notizen ? `<section><h2>Notizen</h2><p class="notizen">${esc(r.notizen).replace(/\n/g, "<br>")}</p></section>` : ""}

      <footer class="rezept-fuss">
        ${r.quelle ? `<a href="${esc(r.quelle)}" target="_blank" rel="noopener">Originalquelle (${esc(r.quelle_typ || new URL(r.quelle).hostname)}) ↗</a>` : ""}
        <a href="${esc(bearbeiten)}" target="_blank" rel="noopener">Auf GitHub bearbeiten ↗</a>
      </footer>
    </article>`;
  window.scrollTo(0, 0);

  const zeichneZutaten = () => {
    const f = portionen / basis;
    let gruppe = null;
    $("#zutaten").innerHTML = (r.zutaten || []).map((z, i) => {
      let kopf = "";
      if (z.gruppe !== gruppe) { gruppe = z.gruppe; if (gruppe) kopf = `<li class="gruppe">${esc(gruppe)}</li>`; }
      return `${kopf}<li data-i="${i}"><span class="menge">${esc(mengeText(z, f))}</span> <span>${esc(z.name)}</span></li>`;
    }).join("");
    $("#portionen").textContent = portionen;
    $("#zutaten").querySelectorAll("li[data-i]").forEach((li) => li.onclick = () => li.classList.toggle("abgehakt"));
  };
  zeichneZutaten();
  const setze = (n) => { portionen = Math.max(1, n); state.portionen[id] = portionen; if (portionen === basis) delete state.portionen[id]; speichern(); zeichneZutaten(); };
  $("#weniger").onclick = () => setze(portionen - 1);
  $("#mehr").onclick = () => setze(portionen + 1);

  const knopf = $("#auf-liste");
  if (knopf) knopf.onclick = () => {
    const f = portionen / basis;
    for (const z of r.zutaten) zurListe(z, f, r);
    speichern(); aktualisiereBadges();
    knopf.textContent = "✓ Hinzugefügt";
    setTimeout(() => (knopf.textContent = "🛒 Auf die Einkaufsliste"), 1500);
  };
  $("#inhalt").querySelectorAll(".chips a").forEach((a) => a.onclick = () => {
    state.filter = { [a.dataset.k]: [a.dataset.v] }; state.suche = ""; $("#suche").value = "";
    speichern(); baueFilter();
  });
  $("#inhalt").querySelectorAll("[data-gross]").forEach((img) => img.onclick = () => {
    $("#bild-gross").src = img.dataset.gross; $("#bild-dialog").showModal();
  });
}

// ------------------------------------------------------------ Einkaufsliste
function zurListe(z, f, r) {
  const schluessel = norm(z.name) + "|" + (z.einheit || "");
  const vorhanden = state.einkauf.find((e) => e.schluessel === schluessel && !e.erledigt);
  const menge = z.menge != null ? z.menge * f : null;
  const bis = z.bis != null ? z.bis * f : null;
  if (vorhanden) {
    if (menge != null && vorhanden.menge != null) {
      vorhanden.bis = vorhanden.bis != null || bis != null ? (vorhanden.bis ?? vorhanden.menge) + (bis ?? menge) : null;
      vorhanden.menge += menge;
    }
    if (!vorhanden.rezepte.includes(r.title)) vorhanden.rezepte.push(r.title);
  } else {
    state.einkauf.push({ schluessel, name: z.name, einheit: z.einheit, menge, bis, rezepte: [r.title], erledigt: false });
  }
}

function einkaufText(e) {
  return `${e.menge != null ? mengeText({ menge: e.menge, bis: e.bis, einheit: e.einheit }, 1) + " " : ""}${e.name}`;
}

function zeigeEinkauf() {
  const offen = state.einkauf.filter((e) => !e.erledigt);
  const erledigt = state.einkauf.filter((e) => e.erledigt);
  const zeile = (e) => `<li class="${e.erledigt ? "erledigt" : ""}" data-s="${esc(e.schluessel)}" data-e="${e.erledigt ? 1 : 0}">
    <span class="haken">${e.erledigt ? "☑" : "☐"}</span><span><b>${esc(einkaufText(e))}</b><small>${esc(e.rezepte.join(", "))}</small></span></li>`;
  $("#inhalt").innerHTML = `
    <section class="einkauf">
      <h1>Einkaufsliste</h1>
      <form id="eigen" class="eigen"><input name="t" placeholder="Eigenen Eintrag hinzufügen …" autocomplete="off"><button class="knopf">+</button></form>
      ${state.einkauf.length ? "" : `<p class="leer">Die Liste ist leer. Öffne ein Rezept und tippe auf „Auf die Einkaufsliste“.</p>`}
      <ul class="einkaufsliste">${offen.map(zeile).join("")}</ul>
      ${erledigt.length ? `<h2 class="klein">Erledigt</h2><ul class="einkaufsliste">${erledigt.map(zeile).join("")}</ul>` : ""}
      ${state.einkauf.length ? `<div class="knopfreihe">
        ${navigator.share ? `<button class="knopf" id="teilen">Teilen</button>` : `<button class="knopf" id="kopieren">Kopieren</button>`}
        ${erledigt.length ? `<button class="knopf-zweit" id="erledigte-weg">Erledigte entfernen</button>` : ""}
        <button class="knopf-zweit" id="alles-weg">Alles löschen</button></div>` : ""}
    </section>`;
  $("#inhalt").querySelectorAll("li[data-s]").forEach((li) => li.onclick = () => {
    const e = state.einkauf.find((x) => x.schluessel === li.dataset.s && String(+x.erledigt) === li.dataset.e);
    if (e) e.erledigt = !e.erledigt;
    speichern(); zeigeEinkauf(); aktualisiereBadges();
  });
  $("#eigen").onsubmit = (ev) => {
    ev.preventDefault();
    const t = ev.target.t.value.trim();
    if (!t) return;
    state.einkauf.push({ schluessel: norm(t) + "|eigen" + Date.now(), name: t, einheit: null, menge: null, rezepte: [], erledigt: false });
    speichern(); zeigeEinkauf(); aktualisiereBadges();
    $("#eigen input").focus();
  };
  const text = () => offen.map((e) => "• " + einkaufText(e)).join("\n");
  const teilen = $("#teilen");
  if (teilen) teilen.onclick = () => navigator.share({ title: "Einkaufsliste", text: text() }).catch(() => {});
  const kopieren = $("#kopieren");
  if (kopieren) kopieren.onclick = () => navigator.clipboard.writeText(text()).then(() => (kopieren.textContent = "✓ Kopiert"));
  const ew = $("#erledigte-weg");
  if (ew) ew.onclick = () => { state.einkauf = offen; speichern(); zeigeEinkauf(); };
  $("#alles-weg")?.addEventListener("click", () => {
    if (confirm("Ganze Einkaufsliste löschen?")) { state.einkauf = []; speichern(); zeigeEinkauf(); aktualisiereBadges(); }
  });
}

// ------------------------------------------------------------ Neues Rezept
function zeigeNeu(params) {
  // Android "Teilen"-Ziel liefert url oder text (Instagram packt die URL oft in text).
  const geteilt = params.get("url") || (params.get("text") || "").match(/https?:\/\/\S+/)?.[0] || "";
  $("#inhalt").innerHTML = `
    <section class="neu">
      <h1>Rezept hinzufügen</h1>
      <form id="neu-form">
        <label>Link zum Rezept
          <input name="url" type="url" required placeholder="https://www.chefkoch.de/…" value="${esc(geteilt)}"></label>
        <label>Notiz (optional)
          <textarea name="notiz" rows="3" placeholder="z. B. „mit weniger Zucker probieren“"></textarea></label>
        <button class="knopf">Weiter zu GitHub →</button>
      </form>
      <p class="erklaerung">Auf GitHub öffnet sich ein vorausgefülltes Formular. Tippe dort auf <b>Create</b>.
      Ein paar Minuten später ist das Rezept automatisch in der App.
      Funktioniert am besten mit Rezept-Webseiten (Chefkoch, Lecker, Kitchen Stories, Blogs …).
      Bei Instagram/TikTok wird ein Platzhalter angelegt, den du ergänzt – oder du lädst im Formular Screenshots hoch.</p>
    </section>`;
  $("#neu-form").onsubmit = (ev) => {
    ev.preventDefault();
    const f = ev.target;
    const u = new URL(`https://github.com/${CFG.repo}/issues/new`);
    u.searchParams.set("template", "neues-rezept.yml");
    u.searchParams.set("title", "Rezept: " + f.url.value);
    u.searchParams.set("url", f.url.value);
    if (f.notiz.value) u.searchParams.set("notiz", f.notiz.value);
    location.href = u.toString();
  };
}

laden();
if ("serviceWorker" in navigator) navigator.serviceWorker.register("sw.js");
