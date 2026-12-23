// Mein Team: Startelf, Bank, Captain und Vize festlegen (AUF-01 bis AUF-03, UI-04 bis UI-09, UI-16).
// Antippen wählt einen Spieler und markiert gültige Tauschpartner, Ziehen tauscht direkt.
// Verbindlich prüft die Datenbank (aufstellung_speichern).
(() => {
  const start = JSON.parse(document.getElementById("team-daten").textContent);
  const kopie = () => start.map((s) => ({ ...s })).sort((a, b) => a.platz - b.platz);
  let spieler = kopie();          // Reihenfolge = Platz 1..15
  let gewaehlt = null;
  let ungespeichert = false;
  const $ = (id) => document.getElementById(id);
  const vorlage = $("trikot-vorlage");
  const BEARBEITBAR = window.BEARBEITBAR;

  const istElf = (s) => spieler.indexOf(s) < 11;
  const zaehl = (liste, pos) => liste.filter((s) => s.pos === pos).length;
  const nachname = (n) => n.split(" ").slice(-1)[0];
  const elfGueltig = (e) => zaehl(e, "TH") === 1 && zaehl(e, "VE") >= 3 && zaehl(e, "ST") >= 1;

  function tauschMoeglich(a, b) {
    if (a === b) return false;
    const i = spieler.indexOf(a), j = spieler.indexOf(b);
    if (i < 11 && j < 11) return false;            // innerhalb der Startelf ändert ein Tausch nichts
    if (i >= 11 && j >= 11) return true;           // Bankreihenfolge
    const neu = [...spieler];
    [neu[i], neu[j]] = [neu[j], neu[i]];
    return elfGueltig(neu.slice(0, 11));
  }

  function tauschen(a, b) {
    const i = spieler.indexOf(a), j = spieler.indexOf(b);
    [spieler[i], spieler[j]] = [spieler[j], spieler[i]];
    // Wer für den Captain oder Vize in die Elf kommt, übernimmt die Binde
    const [raus, rein] = i < 11 ? [a, b] : [b, a];
    if (Math.min(i, j) < 11 && Math.max(i, j) >= 11) {
      for (const rolle of ["captain", "vize"]) if (raus[rolle]) { raus[rolle] = false; rein[rolle] = true; }
    }
    ungespeichert = true;
    gewaehlt = null;
    zeichnen();
  }

  function karte(s, bankNr) {
    const b = document.createElement("button");
    b.type = "button";
    b.dataset.id = s.id;
    b.className = "platz" + (bankNr ? " bankplatz" : "");
    if (gewaehlt === s) b.classList.add("gewaehlt");
    else if (gewaehlt) b.classList.add(tauschMoeglich(gewaehlt, s) ? "partner" : "kein-partner");
    const ausfall = s.ausfall === "verletzung" ? "verletzt" : s.ausfall === "sperre" ? "gesperrt" : "";
    b.setAttribute("aria-label", [s.name, s.pos, bankNr && `Bank ${bankNr}`, s.captain && "Captain", s.vize && "Vize-Captain",
      ausfall, `gegen ${s.gegner}`].filter(Boolean).join(", "));
    b.setAttribute("aria-pressed", gewaehlt === s);
    const svg = vorlage.content.firstElementChild.cloneNode(true);
    svg.style.setProperty("--c1", s.c1); svg.style.setProperty("--c2", s.c2);
    b.append(svg);
    const marke = (text, klasse, titel) => b.append(Object.assign(document.createElement("span"), { className: "badge " + klasse, textContent: text, title: titel }));
    if (s.captain) marke("C", "c", "Captain");
    if (s.vize) marke("V", "", "Vize-Captain");
    if (ausfall) marke(s.ausfall === "verletzung" ? "✚" : "▮", "ausfall-" + s.ausfall, ausfall);
    b.append(
      Object.assign(document.createElement("span"), { className: "name", textContent: nachname(s.name) }),
      Object.assign(document.createElement("span"), { className: "info", textContent: bankNr ? `${bankNr}. ${s.pos} · ${s.gegner}` : s.gegner }));
    return b;
  }

  function zeichnen() {
    const fokus = document.activeElement?.dataset?.id;
    const elf = spieler.slice(0, 11), bank = spieler.slice(11);
    for (const pos of ["TH", "VE", "MF", "ST"]) {
      document.querySelector(`[data-reihe=${pos}]`).replaceChildren(...elf.filter((s) => s.pos === pos).map((s) => karte(s)));
    }
    $("bank").replaceChildren($("bank").querySelector(".label"), ...bank.map((s, i) => karte(s, i + 1)));
    $("formation").textContent = `${zaehl(elf, "VE")}-${zaehl(elf, "MF")}-${zaehl(elf, "ST")}`;
    if (fokus) document.querySelector(`.platz[data-id="${fokus}"]`)?.focus({ preventScroll: true });
    if (!BEARBEITBAR) return;
    $("speichern").disabled = !ungespeichert;
    $("zuruecksetzen").disabled = !ungespeichert;
    $("speicherstand").textContent = ungespeichert ? "Noch nicht gespeichert" : "Gespeichert";
    $("speicherstand").classList.toggle("offen", ungespeichert);
    blattZeigen();
  }

  function meldung(text, art) {
    $("meldungen").replaceChildren(...(text ? [Object.assign(document.createElement("div"), { className: "meldung " + art, textContent: text })] : []));
  }

  // Blatt mit Infos und Aktionen zum gewählten Spieler (UI-09). Es deckt das Feld nicht ab,
  // damit die markierten Tauschpartner antippbar bleiben.
  let blattId = null;
  async function blattZeigen() {
    const blatt = $("spielerblatt");
    blatt.hidden = !gewaehlt;
    document.body.classList.toggle("blatt-offen", !!gewaehlt);
    if (!gewaehlt) { blattId = null; return; }
    const s = gewaehlt, elf = istElf(s);
    $("als-captain").disabled = !elf || s.captain;
    $("als-vize").disabled = !elf || s.vize;
    const partner = spieler.filter((x) => tauschMoeglich(s, x)).length;
    $("blatt-hinweis").textContent = partner ? "Tippe einen markierten Spieler an, um zu tauschen." : "Kein gültiger Tausch möglich.";
    if (blattId === s.id) return;
    blattId = s.id;
    $("blatt-name").textContent = s.name;
    $("blatt-kurz").textContent = `${s.preis.toFixed(1)} Mio. · ${s.saisonpunkte} Punkte · ${s.gegner}`;
    blatt.classList.remove("gross");
    // Auf dem Handy die Bank über das Blatt holen, damit die Tauschpartner sichtbar sind
    if (elf && window.matchMedia("(max-width: 900px)").matches) $("bank").scrollIntoView({ behavior: "smooth", block: "end" });
    $("blatt-details").innerHTML = "";
    try {
      const r = await fetch(`${window.SPIELER_URL}${s.id}?popup=1`);
      if (r.ok && blattId === s.id) $("blatt-details").innerHTML = await r.text();
    } catch { /* Infos fehlen, Aktionen gehen trotzdem */ }
  }

  function antippen(s) {
    meldung("");
    if (gewaehlt && gewaehlt !== s && tauschMoeglich(gewaehlt, s)) return tauschen(gewaehlt, s);
    gewaehlt = gewaehlt === s ? null : s;
    zeichnen();
  }

  function rolle(art) {
    const andere = art === "captain" ? "vize" : "captain";
    const bisher = spieler.find((s) => s[art]);
    // War er schon Vize und wird Captain (oder umgekehrt), tauschen die beiden die Rollen
    if (gewaehlt[andere] && bisher) bisher[andere] = true;
    gewaehlt[andere] = false;
    for (const s of spieler) s[art] = s === gewaehlt;
    ungespeichert = true;
    gewaehlt = null;
    zeichnen();
  }

  // Ziehen mit Maus, Finger oder Stift (UI-04, UI-06) --------------------------
  let zug = null;
  const ziehBereich = $("aufstellung");

  function zugStarten(e) {
    const el = e.target.closest(".platz");
    if (!el || e.button) return;
    zug = { el, s: spieler.find((x) => String(x.id) === el.dataset.id), x: e.clientX, y: e.clientY, aktiv: false, zeiger: e.pointerId };
    if (e.pointerType !== "mouse") {
      // Finger: erst nach kurzem Halten ziehen, sonst liesse sich die Seite nicht mehr scrollen
      zug.warten = setTimeout(() => { if (zug) { navigator.vibrate?.(10); zugAktiv(); } }, 220);
    }
  }
  function zugAktiv() {
    zug.aktiv = true;
    const kasten = zug.el.getBoundingClientRect();
    zug.geist = zug.el.cloneNode(true);
    zug.geist.className = "platz geist";
    zug.geist.style.width = kasten.width + "px";
    document.body.append(zug.geist);
    gewaehlt = zug.s;
    document.body.classList.add("zieht");
    document.querySelectorAll("#aufstellung .platz").forEach((el) => {
      const s = spieler.find((x) => String(x.id) === el.dataset.id);
      el.classList.toggle("partner", tauschMoeglich(zug.s, s));
      el.classList.toggle("kein-partner", s !== zug.s && !tauschMoeglich(zug.s, s));
      el.classList.toggle("gezogen", s === zug.s);
    });
    geistBewegen(zug.x, zug.y);
  }
  function geistBewegen(x, y) {
    zug.geist.style.transform = `translate(${x}px, ${y}px) translate(-50%, -60%)`;
    const ziel = document.elementFromPoint(x, y)?.closest("#aufstellung .platz.partner");
    if (ziel !== zug.ziel) { zug.ziel?.classList.remove("ziel"); ziel?.classList.add("ziel"); zug.ziel = ziel; }
  }
  function zugBewegen(e) {
    if (!zug || e.pointerId !== zug.zeiger) return;
    if (!zug.aktiv) {
      if (Math.hypot(e.clientX - zug.x, e.clientY - zug.y) < 6) return;
      if (e.pointerType !== "mouse") return zugEnde();       // Finger scrollt
      zugAktiv();
    }
    e.preventDefault();
    geistBewegen(e.clientX, e.clientY);
  }
  function zugEnde() {
    if (!zug) return;
    clearTimeout(zug.warten);
    zug.geist?.remove();
    document.body.classList.remove("zieht");
    zug = null;
  }
  function zugLoslassen(e) {
    if (!zug || e.pointerId !== zug.zeiger) return;
    const { aktiv, s, ziel } = zug;
    zugEnde();
    if (!aktiv) return;                                       // war nur ein Antippen, das behandelt click
    e.preventDefault();
    klickSperre = performance.now() + 350;                    // der Klick nach dem Ziehen zählt nicht
    gewaehlt = null;
    const partner = ziel && spieler.find((x) => String(x.id) === ziel.dataset.id);
    if (partner) tauschen(s, partner); else zeichnen();
  }
  let klickSperre = 0;

  if (BEARBEITBAR) {
    ziehBereich.addEventListener("pointerdown", zugStarten);
    window.addEventListener("pointermove", zugBewegen, { passive: false });
    window.addEventListener("pointerup", zugLoslassen);
    window.addEventListener("pointercancel", () => { if (zug) { const aktiv = zug.aktiv; zugEnde(); if (aktiv) { gewaehlt = null; zeichnen(); } } });
    // Während des Ziehens darf der Finger die Seite nicht scrollen
    document.addEventListener("touchmove", (e) => { if (zug?.aktiv) e.preventDefault(); }, { passive: false });
    ziehBereich.addEventListener("contextmenu", (e) => { if (zug) e.preventDefault(); });
    ziehBereich.addEventListener("dragstart", (e) => e.preventDefault());
    ziehBereich.addEventListener("click", (e) => {
      const el = e.target.closest(".platz");
      if (el && performance.now() > klickSperre) antippen(spieler.find((x) => String(x.id) === el.dataset.id));
    });
    document.addEventListener("keydown", (e) => { if (e.key === "Escape" && gewaehlt) { gewaehlt = null; zeichnen(); } });

    $("als-captain").onclick = () => rolle("captain");
    $("als-vize").onclick = () => rolle("vize");
    $("blatt-mehr").onclick = () => $("spielerblatt").classList.add("gross");
    $("blatt-zu").onclick = () => { gewaehlt = null; zeichnen(); };
    $("zuruecksetzen").onclick = () => { spieler = kopie(); gewaehlt = null; ungespeichert = false; meldung(""); zeichnen(); };
    $("speichern").onclick = async () => {
      $("speichern").disabled = true;
      const res = await window.senden(window.AUFSTELLUNG_URL, {
        plaetze: spieler.map((s) => s.id),
        captain: spieler.find((s) => s.captain)?.id, vize: spieler.find((s) => s.vize)?.id,
      });
      if (!res.ok) { meldung(res.fehler, "fehler"); $("speichern").disabled = false; return; }
      ungespeichert = false;
      start.splice(0, start.length, ...spieler.map((s, i) => ({ ...s, platz: i + 1 })));
      zeichnen();
      meldung("Aufstellung gespeichert.", "ok");
    };
    // Chips laden die Seite neu: ungespeicherte Aufstellung nicht still verlieren
    document.querySelectorAll("form[data-chip]").forEach((f) => f.addEventListener("submit", (e) => {
      if (ungespeichert) { e.preventDefault(); meldung("Speichere zuerst deine Aufstellung, danach den Chip.", "fehler"); return; }
      if (f.dataset.chip && !confirm(f.dataset.chip)) e.preventDefault();
    }));
    window.addEventListener("beforeunload", (e) => { if (ungespeichert) e.preventDefault(); });
  } else {
    ziehBereich.addEventListener("click", (e) => {
      const el = e.target.closest(".platz");
      if (el) window.popup.oeffnen(window.SPIELER_URL + el.dataset.id);
    });
  }
  zeichnen();
})();
