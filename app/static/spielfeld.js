// Kader auf dem Spielfeld zusammenstellen (KAD-01 bis KAD-05, UI-02, UI-13).
// Nur Anzeige und Sofort-Prüfung. Verbindlich prüft die Datenbank (kader_speichern).
(() => {
  const SOLL = { TH: 2, VE: 5, MF: 5, ST: 3 };
  const BUDGET = 100, MAX_PRO_VEREIN = 3;

  const start = JSON.parse(document.getElementById("kader-daten").textContent);
  let kader = start.map((s) => ({ ...s }));
  let gewaehlt = null;   // Position, auf die die Liste gerade gefiltert ist
  let ungespeichert = false;

  const $ = (id) => document.getElementById(id);
  const vorlage = $("trikot-vorlage");

  const trikot = (s) => {
    const svg = vorlage.content.firstElementChild.cloneNode(true);
    svg.style.setProperty("--c1", s.c1);
    svg.style.setProperty("--c2", s.c2);
    return svg;
  };
  const summe = () => kader.reduce((a, s) => a + s.preis, 0);
  const proVerein = () => kader.reduce((m, s) => (m[s.verein] = (m[s.verein] || 0) + 1, m), {});
  const nachname = (name) => name.split(" ").slice(-1)[0];

  function pruefen(s) {
    if (kader.some((k) => k.id === s.id)) return "Ist schon im Kader.";
    if (kader.filter((k) => k.pos === s.pos).length >= SOLL[s.pos]) return `Alle ${SOLL[s.pos]} Plätze für ${s.pos} sind besetzt.`;
    if ((proVerein()[s.verein] || 0) >= MAX_PRO_VEREIN) return `Schon ${MAX_PRO_VEREIN} Spieler von ${s.kuerzel}.`;
    if (summe() + s.preis > BUDGET + 1e-9) return `Zu teuer: Es fehlen ${(summe() + s.preis - BUDGET).toFixed(1)} Mio.`;
    return null;
  }

  function zeichnen() {
    for (const pos of Object.keys(SOLL)) {
      const reihe = document.querySelector(`[data-reihe=${pos}]`);
      reihe.replaceChildren();
      const drin = kader.filter((s) => s.pos === pos);
      for (let i = 0; i < SOLL[pos]; i++) {
        const s = drin[i];
        const b = document.createElement("button");
        b.type = "button";
        if (s) {
          b.className = "platz";
          b.title = `${s.name} ersetzen: entfernt ihn und zeigt alle ${pos}`;
          b.append(trikot(s));
          const n = document.createElement("span"); n.className = "name"; n.textContent = nachname(s.name);
          const info = document.createElement("span"); info.className = "info"; info.textContent = `${s.preis.toFixed(1)} · ${s.gegner || s.kuerzel}`;
          b.append(n, info);
          b.onclick = () => { kader = kader.filter((k) => k.id !== s.id); ungespeichert = true; positionWaehlen(pos); zeichnen(); };
        } else {
          b.className = "platz leer" + (gewaehlt === pos ? " gewaehlt" : "");
          b.title = `${pos} wählen`;
          const slot = document.createElement("span"); slot.className = "slot"; slot.textContent = "+";
          const n = document.createElement("span"); n.className = "info"; n.textContent = pos;
          b.append(slot, n);
          b.onclick = () => positionWaehlen(pos);
        }
        reihe.append(b);
      }
    }
    const wert = summe(), rest = BUDGET - wert;
    $("restbudget").textContent = rest.toFixed(1);
    $("restbudget").classList.toggle("schlecht", rest < 0);
    $("kaderwert").textContent = wert.toFixed(1);
    $("budgetbalken").style.width = Math.min(100, wert / BUDGET * 100) + "%";
    $("anzahl").textContent = `${kader.length}/15`;
    $("anzahlbalken").style.width = (kader.length / 15 * 100) + "%";
    const gruende = kaderGruende();
    $("speichern").disabled = gruende.length > 0 || !ungespeichert;
    $("grund").textContent = ungespeichert || kader.length < 15 ? gruende[0] || "" : "";
    listeMarkieren();
  }

  // Warum «Speichern» gesperrt ist (UI-13)
  function kaderGruende() {
    const g = [];
    for (const [pos, n] of Object.entries(SOLL)) {
      const ist = kader.filter((s) => s.pos === pos).length;
      if (ist < n) g.push(`Es fehlen noch ${n - ist} ${pos}.`);
    }
    if (summe() > BUDGET + 1e-9) g.push(`Budget um ${(summe() - BUDGET).toFixed(1)} Mio. überschritten.`);
    return g;
  }

  // Zeilen der Spielerliste: im Kader / nicht wählbar markieren
  function listeMarkieren() {
    const ids = new Set(kader.map((s) => s.id));
    document.querySelectorAll("#tabelle tr[data-spieler]").forEach((tr) => {
      const s = JSON.parse(tr.dataset.spieler);
      tr.classList.toggle("drin", ids.has(s.id));
      const grund = ids.has(s.id) ? null : pruefen(s);
      tr.classList.toggle("gesperrt", !!grund);
      tr.title = grund || (ids.has(s.id) ? "Im Kader" : "Ins Kader aufnehmen");
      tr.querySelector(".plus").textContent = ids.has(s.id) ? "✓" : "+";
    });
  }

  function positionWaehlen(pos) {
    gewaehlt = pos;
    const radio = document.querySelector(`#filter input[name=position][value="${pos}"]`);
    if (radio && !radio.checked) {
      radio.checked = true;
      htmx.trigger("#filter", "change");
    }
    zeichnen();
  }

  function meldung(text, art = "") {
    const m = document.createElement("div");
    m.className = "meldung " + art;
    m.textContent = text;
    $("meldungen").replaceChildren(m);
  }

  document.getElementById("tabelle").addEventListener("click", (e) => {
    const tr = e.target.closest("tr[data-spieler]");
    if (!tr) return;
    const s = JSON.parse(tr.dataset.spieler);
    if (kader.some((k) => k.id === s.id)) {
      kader = kader.filter((k) => k.id !== s.id);
    } else {
      const grund = pruefen(s);
      if (grund) return meldung(grund, "fehler");
      kader.push(s);
      $("meldungen").replaceChildren();
    }
    ungespeichert = true;
    zeichnen();
  });

  // «Nur bezahlbare» richtet sich nach dem aktuellen Restbudget auf dem Feld (UI-12)
  document.body.addEventListener("htmx:configRequest", (e) => {
    if (e.target.id === "filter") e.detail.parameters.budget = (BUDGET - summe()).toFixed(1);
  });

  document.body.addEventListener("htmx:afterSwap", (e) => { if (e.target.id === "tabelle") listeMarkieren(); });

  $("zuruecksetzen").onclick = () => { kader = start.map((s) => ({ ...s })); ungespeichert = false; $("meldungen").replaceChildren(); zeichnen(); };

  $("speichern").onclick = async () => {
    $("speichern").disabled = true;
    const reihenfolge = ["TH", "VE", "MF", "ST"];
    const ids = [...kader].sort((a, b) => reihenfolge.indexOf(a.pos) - reihenfolge.indexOf(b.pos)).map((s) => s.id);
    const r = await fetch(window.SPEICHERN_URL, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ spieler: ids }),
    });
    const res = await r.json();
    if (!res.ok) { meldung(res.fehler, "fehler"); $("speichern").disabled = false; return; }
    ungespeichert = false;
    const e = res.ergebnis || {};
    meldung(`Gespeichert. Restbudget ${Number(e.restbudget).toFixed(1)} Mio.` +
            (e.punkteabzug ? `, Punkteabzug ${e.punkteabzug}.` : "."), "ok");
    setTimeout(() => (window.location = window.TEAM_URL), 900);
  };

  window.addEventListener("beforeunload", (e) => { if (ungespeichert) e.preventDefault(); });   // UI-16

  zeichnen();
})();
