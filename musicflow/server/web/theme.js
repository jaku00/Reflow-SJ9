// Theme: chosen background, light that follows the pointer, 3D tilt and staggered fade-in.
// Usage: <script src="theme.js"></script> at the end of <body>. Creates #fond if missing.
// The chosen background is stored in localStorage ("reflow-fond"); otherwise data-fond on <body>, or "minuit".
//
(function () {
  const FONDS = ["minuit", "aurore", "maillage", "prisme", "ocean", "lagon", "emeraude", "rose", "ambre", "crepuscule", "brume",
                 "degrade", "graphite", "noir", "voiles", "voiles-nuit", "voiles-graphite", "neon", "neon-bleu"];
  const FORMES = ["voiles", "voiles-nuit", "voiles-graphite", "neon", "neon-bleu"];
  const memo = (k, v) => { try { if (v === undefined) return localStorage.getItem(k); localStorage.setItem(k, v); } catch (e) { return null; } };
  const calme = matchMedia("(prefers-reduced-motion: reduce)").matches;

  let calque = document.getElementById("fond");
  if (!calque) { calque = document.createElement("div"); calque.id = "fond"; document.body.prepend(calque); }
  const poser = (fond, anime = memo("reflow-fond-anime") !== "0") => {
    if (!FONDS.includes(fond)) fond = "minuit";
    calque.className = `f-${fond}` + (anime && !FORMES.includes(fond) ? " anime" : "");
    memo("reflow-fond", fond);
  };
  poser(memo("reflow-fond") || document.body.dataset.fond || "minuit");

  if (matchMedia("(hover: hover) and (pointer: fine)").matches) {
    document.addEventListener("pointermove", (e) => {
      const el = e.target.closest && e.target.closest(".lueur, .carte");
      if (el) { const r = el.getBoundingClientRect(); el.style.setProperty("--mx", `${e.clientX - r.left}px`); el.style.setProperty("--my", `${e.clientY - r.top}px`); }
      const t = !calme && e.target.closest && e.target.closest(".incline");
      if (t) {
        const r = t.getBoundingClientRect(), x = (e.clientX - r.left) / r.width - .5, y = (e.clientY - r.top) / r.height - .5;
        t.style.transform = `perspective(700px) rotateX(${(-y * 7).toFixed(2)}deg) rotateY(${(x * 7).toFixed(2)}deg) translateY(-3px)`;
      }
    }, { passive: true });
    document.addEventListener("pointerout", (e) => {
      const t = e.target.closest && e.target.closest(".incline");
      if (t && !t.contains(e.relatedTarget)) t.style.transform = "";
    }, { passive: true });
  }

  // apparition en cascade, une seule fois par chargement
  const apparition = (racine = document) => {
    if (calme || document.body.dataset.vu) return;
    document.body.dataset.vu = "1"; document.body.classList.add("anim");
    racine.querySelectorAll(".apparait, .carte").forEach((el, i) => el.style.setProperty("--i", Math.min(i, 24)));
    setTimeout(() => document.body.classList.remove("anim"), 2200);
  };
  const nb = (x, d = 0) => x == null || isNaN(x) ? "—" : Number(x).toLocaleString("fr-FR", { maximumFractionDigits: d, minimumFractionDigits: d });
  window.reflowTheme = Object.assign(window.reflowTheme || {}, { fond: poser, fonds: FONDS, apparition, nb });
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", () => apparition());
  else apparition();
})();
