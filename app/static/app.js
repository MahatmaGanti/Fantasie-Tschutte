// Auf jeder Seite: Popup für Spieler, Dialoge schliessen.
// Elemente mit data-popup="/spieler/5" öffnen das Popup mit dem Inhalt dieser Adresse.
window.popup = (() => {
  const dialog = document.getElementById("popup");
  const inhalt = document.getElementById("popup-inhalt");

  // aktionen: [{ text, klasse, klick }], erscheinen unter dem Inhalt
  async function oeffnen(url, aktionen = []) {
    inhalt.replaceChildren(Object.assign(document.createElement("p"), { className: "muted", textContent: "Lädt …" }));
    if (!dialog.open) dialog.showModal();
    try {
      const r = await fetch(url + (url.includes("?") ? "&" : "?") + "popup=1");
      if (!r.ok) throw new Error(r.status);
      inhalt.innerHTML = await r.text();           // eigenes, von Jinja maskiertes HTML
    } catch {
      inhalt.replaceChildren(Object.assign(document.createElement("p"), { textContent: "Das hat nicht geklappt. Bitte versuch es nochmals." }));
    }
    if (aktionen.length) {
      const leiste = Object.assign(document.createElement("div"), { className: "aktionen popup-aktionen" });
      for (const a of aktionen) {
        const b = Object.assign(document.createElement("button"), { type: "button", className: "knopf " + (a.klasse || ""), textContent: a.text });
        b.onclick = () => { dialog.close(); a.klick(); };
        leiste.append(b);
      }
      inhalt.append(leiste);
    }
  }
  function zeigen(html) {
    inhalt.innerHTML = html;
    if (!dialog.open) dialog.showModal();
  }
  return { oeffnen, zeigen, schliessen: () => dialog.close(), inhalt };
})();

document.addEventListener("click", (e) => {
  const ausloeser = e.target.closest("[data-popup]");
  if (ausloeser && !e.ctrlKey && !e.metaKey) { e.preventDefault(); window.popup.oeffnen(ausloeser.dataset.popup); return; }
  const oeffner = e.target.closest("[data-dialog]");
  if (oeffner) { document.getElementById(oeffner.dataset.dialog).showModal(); return; }
  if (e.target.closest("[data-zu]") || e.target.tagName === "DIALOG") e.target.closest("dialog")?.close();
});

// JSON an den Server schicken. Antwort immer { ok, fehler?, ... }, auch bei Netzproblemen.
window.senden = async (url, daten) => {
  try {
    const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(daten) });
    if (!(r.headers.get("Content-Type") || "").includes("json")) throw new Error(r.status);
    return await r.json();
  } catch {
    return { ok: false, fehler: "Keine Verbindung zum Server. Deine Änderungen sind noch da, versuch es gleich nochmals." };
  }
};
