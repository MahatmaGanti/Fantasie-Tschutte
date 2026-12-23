// Mein Team: Startelf, Bank, Captain und Vize festlegen (AUF-01 bis AUF-03, UI-04 bis UI-08, UI-16).
// Antippen-zum-Tauschen. Verbindlich prüft die Datenbank (aufstellung_speichern).
(() => {
  const start = JSON.parse(document.getElementById("team-daten").textContent);
  const kopie = () => start.map((s) => ({ ...s })).sort((a, b) => a.platz - b.platz);
  let spieler = kopie();          // Reihenfolge = Platz 1..15
  let gewaehlt = null;
  let ungespeichert = false;
  const $ = (id) => document.getElementById(id);
  const vorlage = $("trikot-vorlage");

  const elf = () => spieler.slice(0, 11);
  const bank = () => spieler.slice(11);
  const nachname = (n) => n.split(" ").slice(-1)[0];
  const zaehl = (liste, pos) => liste.filter((s) => s.pos === pos).length;

  function fehler() {
    const e = elf(), f = [];
    if (zaehl(e, "TH") !== 1) f.push("In der Startelf steht genau 1 Torhüter.");
    if (zaehl(e, "VE") < 3) f.push("In der Startelf stehen mindestens 3 Verteidiger.");
    if (zaehl(e, "ST") < 1) f.push("In der Startelf steht mindestens 1 Stürmer.");
    const c = spieler.find((s) => s.captain), v = spieler.find((s) => s.vize);
    if (!c || !v) f.push("Bestimme einen Captain und einen Vize-Captain.");
    else if (!e.includes(c) || !e.includes(v)) f.push("Captain und Vize-Captain müssen in der Startelf stehen.");
    return f;
  }

  function karte(s, aufBank, nr) {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "platz" + (gewaehlt === s ? " gewaehlt" : "") + (aufBank ? " bankplatz" : "");
    b.title = `${s.name} (${s.pos})`;
    const svg = vorlage.content.firstElementChild.cloneNode(true);
    svg.style.setProperty("--c1", s.c1); svg.style.setProperty("--c2", s.c2);
    b.append(svg);
    if (s.captain || s.vize) {
      const badge = document.createElement("span");
      badge.className = "badge" + (s.captain ? " c" : "");
      badge.textContent = s.captain ? "C" : "V";
      badge.title = s.captain ? "Captain" : "Vize-Captain";
      b.append(badge);
    }
    const n = document.createElement("span"); n.className = "name";
    n.textContent = nachname(s.name) + (s.ausfall === "verletzung" ? " ✚" : s.ausfall === "sperre" ? " ▮" : "");
    const info = document.createElement("span"); info.className = "info";
    info.textContent = aufBank ? `${nr}. · ${s.pos} · ${s.gegner}` : s.gegner;
    b.append(n, info);
    if (window.BEARBEITBAR) b.onclick = () => waehlen(s);
    return b;
  }

  function zeichnen() {
    for (const pos of ["TH", "VE", "MF", "ST"]) {
      const reihe = document.querySelector(`[data-reihe=${pos}]`);
      reihe.replaceChildren(...elf().filter((s) => s.pos === pos).map((s) => karte(s, false)));
    }
    const b = $("bank");
    b.replaceChildren(b.querySelector(".label"), ...bank().map((s, i) => karte(s, true, i + 1)));
    $("formation").textContent = `${zaehl(elf(), "VE")}-${zaehl(elf(), "MF")}-${zaehl(elf(), "ST")}`;
    if (!window.BEARBEITBAR) return;
    const f = fehler();
    $("speichern").disabled = f.length > 0 || !ungespeichert;
    meldung(f[0] || "", f.length ? "fehler" : "");
    $("auswahl").hidden = !gewaehlt;
    if (gewaehlt) $("auswahl-name").textContent = gewaehlt.name;
  }

  function meldung(text, art) {
    const m = $("meldungen");
    if (!text) return m.replaceChildren();
    const d = document.createElement("div");
    d.className = "meldung " + art; d.textContent = text;
    m.replaceChildren(d);
  }

  function waehlen(s) {
    if (!gewaehlt) { gewaehlt = s; return zeichnen(); }
    if (gewaehlt === s) { gewaehlt = null; return zeichnen(); }
    // Tauschen: Plätze der beiden Spieler wechseln
    const i = spieler.indexOf(gewaehlt), j = spieler.indexOf(s);
    [spieler[i], spieler[j]] = [spieler[j], spieler[i]];
    gewaehlt = null; ungespeichert = true;
    zeichnen();
  }

  function rolle(art) {
    if (!gewaehlt) return;
    if (!elf().includes(gewaehlt)) { meldung("Captain und Vize kommen aus der Startelf.", "fehler"); return; }
    for (const s of spieler) {
      if (art === "captain") { if (s === gewaehlt) s.vize = false; s.captain = s === gewaehlt; }
      else { if (s === gewaehlt) s.captain = false; s.vize = s === gewaehlt; }
    }
    gewaehlt = null; ungespeichert = true;
    zeichnen();
  }

  if (window.BEARBEITBAR) {
    $("als-captain").onclick = () => rolle("captain");
    $("als-vize").onclick = () => rolle("vize");
    $("zuruecksetzen").onclick = () => { spieler = kopie(); gewaehlt = null; ungespeichert = false; zeichnen(); };
    $("speichern").onclick = async () => {
      $("speichern").disabled = true;
      const r = await fetch(window.AUFSTELLUNG_URL, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          plaetze: spieler.map((s) => s.id),
          captain: spieler.find((s) => s.captain)?.id, vize: spieler.find((s) => s.vize)?.id,
        }),
      });
      const res = await r.json();
      if (!res.ok) { meldung(res.fehler, "fehler"); $("speichern").disabled = false; return; }
      ungespeichert = false;
      start.splice(0, start.length, ...spieler.map((s, i) => ({ ...s, platz: i + 1 })));
      zeichnen();
      meldung("Aufstellung gespeichert.", "ok");
    };
    window.addEventListener("beforeunload", (e) => { if (ungespeichert) e.preventDefault(); });
  }
  zeichnen();
})();
