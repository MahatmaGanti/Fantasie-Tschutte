// Countdown bis zur nächsten Deadline (AUF-06, INF-01). Die Zeit kommt als UTC vom Server.
document.querySelectorAll(".countdown[data-deadline]").forEach((cd) => {
  const ziel = new Date(cd.dataset.deadline);
  const tick = () => {
    const s = Math.max(0, Math.floor((ziel - new Date()) / 1000));
    const w = { d: Math.floor(s / 86400), h: Math.floor((s % 86400) / 3600), m: Math.floor((s % 3600) / 60), s: s % 60 };
    for (const k in w) {
      const el = cd.querySelector(`[data-t=${k}]`);
      if (el) el.textContent = String(w[k]).padStart(2, "0");
    }
    if (s === 0) cd.classList.add("abgelaufen");
  };
  tick();
  setInterval(tick, 1000);
});
