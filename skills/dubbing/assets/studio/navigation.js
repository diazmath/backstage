// A single local search across prepared videos and saved recordings.
(() => {
  if (document.body.classList.contains("preview")) return;
  const quick = new URLSearchParams(location.search).get("flow") === "express";
  const withFlow = href => {
    if (!quick) return href;
    const url = new URL(href, location.href);
    url.searchParams.set("flow", "express");
    return url.href;
  };
  if (quick) for (const a of document.querySelectorAll('header a, #album-ajouter')) a.href = withFlow(a.href);
  const shortcut = /Mac|iPad|iPhone/.test(navigator.platform) ? "⌘ K" : "Ctrl K";
  const dialog = document.createElement("dialog");
  dialog.id = "site-finder";
  dialog.className = "dlg";
  dialog.setAttribute("aria-label", "Search Backstage");
  dialog.innerHTML = `<form class="search-bar">
    <svg class="ico" aria-hidden="true"><use href="icones.svg#loupe"/></svg>
    <input type="search" aria-label="Search by title, name or dialogue" autocomplete="off" placeholder="Search titles, people or dialogue">
    <button type="button" class="fermer" id="search-close" aria-label="Close search"><svg class="ico" aria-hidden="true"><use href="icones.svg#fermer"/></svg></button>
    </form><div class="search-results"></div>`;
  document.body.append(dialog);
  const input = dialog.querySelector("input"), list = dialog.querySelector(".search-results");
  const fold = value => value.normalize("NFD").replace(/[\u0300-\u036f]/g,"").toLowerCase();
  let videos = [], recordings = [], ready = false;
  function show() {
    if (!ready) return;
    list.replaceChildren();
    const words = fold(input.value).trim().split(/\s+/).filter(Boolean);
    for (const [label, rows] of [["Videos", videos], ["Recordings", recordings]]) {
      const match = rows.filter(row => words.every(w => row.search.includes(w)));
      if (!match.length) continue;
      const title = document.createElement("h3");
      title.textContent = label;
      list.append(title);
      for (const row of match.slice(0, input.value ? match.length : 3)) {
        const a = document.createElement("a");
        a.className = row.film ? "result-album" : "result-video";
        a.href = row.film ? "/album.html?" + new URLSearchParams({dossier:row.dossier,film:row.film})
          : "/#/v/" + encodeURIComponent(row.dossier) + "/who";
        a.href = withFlow(a.href);
        a.innerHTML = '<img loading="lazy" alt=""><span><b></b><small></small></span><svg class="ico" aria-hidden="true"><use href="icones.svg#fleche"/></svg>';
        a.querySelector("img").src = "/api/vignette?" + new URLSearchParams({projet:row.dossier,t:row.photo});
        a.querySelector("b").textContent = row.titre;
        const spoken = row.dialogue && words.filter(w => !row.titleAndNames.includes(w));
        const line = spoken?.length && (row.dialogue.find(t => spoken.every(w => fold(t).includes(w)))
          || row.dialogue.find(t => fold(t).includes(spoken[0])));
        a.querySelector("small").textContent = line ? "“" + line + "”" : row.info;
        a.onclick = e => {
          if (e.metaKey || e.ctrlKey || e.shiftKey) return;
          dialog.close();
          if (!row.film && typeof ouvrirProjet === "function") {
            e.preventDefault();
            if (etat.passe) quitterPasse("accueil");
            ouvrirProjet(row.dossier);
          }
        };
        list.append(a);
      }
    }
    if (!list.childElementCount) list.textContent = videos.length || recordings.length
      ? "No results. Try a different name, title or line." : "Your videos and recordings will appear here.";
  }
  async function open() {
    if (document.querySelector("dialog[open]") || (typeof etat !== "undefined" && (etat.capture || etat.run))) return;
    const full = document.fullscreenElement || document.webkitFullscreenElement;
    (full || document.body).append(dialog);
    ready = false;
    list.textContent = "Searching…";
    input.value = "";
    dialog.showModal();
    input.focus();
    try {
      const [lib, album] = await Promise.all(["/api/projets?dialogue=1","/api/album"].map(async path => {
        const response = await fetch(path);
        if (!response.ok) throw Error();
        return response.json();
      }));
      videos = lib.projets.map(p => {
        const names = [...new Set([...(p.interpretes || []), ...(p.equipe || [])])];
        return {...p, info:[p.roles + (p.roles === 1 ? " role" : " roles"), names.join(", ")].filter(Boolean).join(" · "),
          search:fold([p.titre,...names,...(p.dialogue || [])].join(" ")),
          titleAndNames:fold([p.titre,...names].join(" "))};
      });
      recordings = album.editions.map(e => ({...e, film:e.vues.film,
        info:[new Date(e.date*1000).toLocaleString("en-GB",{dateStyle:"medium",timeStyle:"short"}),e.equipe.join(", ")].filter(Boolean).join(" · "),
        search:fold([e.titre,...e.equipe].join(" "))}));
      ready = true;
      show();
    } catch { list.textContent = "Unable to load videos. Reopen search to try again."; }
  }
  for (const trigger of document.querySelectorAll(".site-search")) {
    trigger.innerHTML = '<svg class="ico" aria-hidden="true"><use href="icones.svg#loupe"/></svg><span>Search</span><kbd></kbd>';
    trigger.querySelector("kbd").textContent = shortcut;
    trigger.title = "Search all videos and recordings (" + shortcut + ")";
    trigger.onclick = open;
  }
  if (new URLSearchParams(location.search).has("find")) window.addEventListener("load", open, {once:true});
  input.oninput = show;
  dialog.querySelector("#search-close").onclick = () => dialog.close();
  dialog.querySelector("form").onsubmit = e => { e.preventDefault(); list.querySelector("a")?.click(); };
  dialog.addEventListener("keydown", e => {
    if (!["ArrowDown","ArrowUp"].includes(e.key)) return;
    const items = [input, ...list.querySelectorAll("a")];
    const index = items.indexOf(document.activeElement);
    e.preventDefault();
    items[(index + (e.key==="ArrowDown"?1:-1) + items.length) % items.length].focus();
  });
  document.addEventListener("keydown", e => {
    if (!(e.metaKey || e.ctrlKey) || e.key.toLowerCase() !== "k") return;
    e.preventDefault();
    if (dialog.open) dialog.close(); else open();
  });
})();
