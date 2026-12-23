// Kader auf dem Spielfeld zusammenstellen (KAD-01 bis KAD-05, UI-02, UI-13).
// Nur Anzeige und Sofort-Prüfung. Verbindlich prüft die Datenbank (kader_speichern).
(() => {
  const SOLL = { TH: 2, VE: 5, MF: 5, ST: 3 };
  const BUDGET = 100, MAX_PRO_VEREIN = 3;

  const start = JSON.parse(document.getElementById("kader-daten").textContent);
  let kader = start.map((s) => ({ ...s }));
  let gewaehlt = null;   // Position, auf die die Liste gerade gefiltert ist
  let ungespeichert = false;
  let letzterWert = null;
  const reihenfolge = ["TH", "VE", "MF", "ST"];
  const ids = () => [...kader].sort((a, b) => reihenfolge.indexOf(a.pos) - reihenfolge.indexOf(b.pos)).map((s) => s.id);
  const geaendert = () => ids().sort().join() !== start.map((s) => s.id).sort().join();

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
          b.setAttribute("aria-label", `${s.name}, ${pos}, ${s.preis.toFixed(1)} Mio.`);
          b.append(trikot(s));
          if (s.ausfall) b.append(Object.assign(document.createElement("span"), { className: "badge ausfall-" + s.ausfall,
            textContent: s.ausfall === "verletzung" ? "✚" : "▮", title: s.ausfall === "verletzung" ? "verletzt" : "gesperrt" }));
          if (start.length && !start.some((k) => k.id === s.id)) b.classList.add("neu");
          const n = document.createElement("span"); n.className = "name"; n.textContent = nachname(s.name);
          const info = document.createElement("span"); info.className = "info"; info.textContent = `${s.preis.toFixed(1)} · ${s.gegner || s.kuerzel}`;
          b.append(n, info);
          b.onclick = () => window.popup.oeffnen(window.SPIELER_URL + s.id,
            [{ text: "Ersetzen", klasse: "akzent", klick: () => ersetzen(s) }]);
        } else {
          b.className = "platz leer" + (gewaehlt === pos ? " gewaehlt" : "");
          b.title = `${pos} wählen`;
          const slot = document.createElement("span"); slot.className = "slot"; slot.textContent = "+";
          const n = document.createElement("span"); n.className = "info"; n.textContent = pos;
          b.append(slot, n);
          b.onclick = () => {
            positionWaehlen(pos);
            if (window.matchMedia("(max-width: 900px)").matches) $("auswahl-bereich").scrollIntoView({ behavior: "smooth" });
          };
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
    ungespeichert = geaendert();
    const gruende = kaderGruende();
    $("speichern").disabled = gruende.length > 0 || !ungespeichert;
    $("zuruecksetzen").disabled = !ungespeichert;
    $("grund").textContent = ungespeichert || kader.length < 15 || rest < -1e-9 ? gruende[0] || "" : "";
    // «Nur bezahlbare» an das neue Restbudget anpassen (UI-12)
    if (wert !== letzterWert && document.querySelector("#filter input[name=bezahlbar]")?.checked) htmx.trigger("#filter", "change");
    letzterWert = wert;
    listeMarkieren();
  }

  function ersetzen(s) {
    kader = kader.filter((k) => k.id !== s.id);
    positionWaehlen(s.pos);
    if (window.matchMedia("(max-width: 900px)").matches) $("auswahl-bereich").scrollIntoView({ behavior: "smooth" });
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

  function zeileWaehlen(tr) {
    const s = JSON.parse(tr.dataset.spieler);
    if (kader.some((k) => k.id === s.id)) {
      kader = kader.filter((k) => k.id !== s.id);
    } else {
      const grund = pruefen(s);
      if (grund) return meldung(grund, "fehler");
      kader.push(s);
      $("meldungen").replaceChildren();
    }
    zeichnen();
  }
  $("tabelle").addEventListener("click", (e) => {
    if (e.target.closest("[data-popup]")) return;              // «i» zeigt nur die Infos
    const tr = e.target.closest("tr[data-spieler]");
    if (tr) zeileWaehlen(tr);
  });

  // «Nur bezahlbare» richtet sich nach dem aktuellen Restbudget auf dem Feld (UI-12)
  document.body.addEventListener("htmx:configRequest", (e) => {
    if (e.target.id === "filter") e.detail.parameters.budget = (BUDGET - summe()).toFixed(1);
  });

  document.body.addEventListener("htmx:afterSwap", (e) => { if (e.target.id === "tabelle") listeMarkieren(); });

  $("zuruecksetzen").onclick = () => { kader = start.map((s) => ({ ...s })); $("meldungen").replaceChildren(); zeichnen(); };

  // Zuerst die Übersicht mit Kosten, erst «Bestätigen» speichert (UI-14)
  $("speichern").onclick = async () => {
    $("speichern").disabled = true;
    const v = await window.senden(window.VORSCHAU_URL, { spieler: ids() });
    $("speichern").disabled = false;
    if (!v.ok) return meldung(v.fehler, "fehler");
    window.popup.zeigen(v.html);
    const knopf = window.popup.inhalt.querySelector("#bestaetigen");
    knopf.onclick = async () => {
      knopf.disabled = true;
      const res = await window.senden(window.SPEICHERN_URL, { spieler: ids() });
      if (!res.ok) { window.popup.schliessen(); return meldung(res.fehler, "fehler"); }
      ungespeichert = false;
      window.location = window.TEAM_URL;
    };
  };

  window.addEventListener("beforeunload", (e) => { if (ungespeichert) e.preventDefault(); });   // UI-16

  zeichnen();
})();
