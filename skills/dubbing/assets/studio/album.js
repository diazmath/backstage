"use strict";

// The standalone player, saved preview and library tab use the same album controls.
function initialiserAlbum(root, params) {
  const $ = s => root.querySelector(s);
  const film = $("#film");
  const preview = root === document && params.has("preview");
  document.body.classList.toggle("preview", preview);
  const vues = [...root.querySelectorAll("[data-vue]")];
  const date = e => new Date(e.date * 1000).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "medium" });
  let enCours, version, editions = [];

  function afficherVoix() {
    $("#voix").replaceChildren();
    $("#voix-label").hidden = !enCours.equipe.length;
    $("#modifier-voix").textContent = enCours.equipe.length ? "Edit names" : "Tag speakers";
    for (const [i,nom] of enCours.equipe.entries()) {
      const b = document.createElement("button");
      b.textContent = nom;
      b.title = "Edit " + nom;
      b.onclick = () => editNames(i);
      $("#voix").append(b);
    }
  }

  const dlg = $("#dlg-voix");
  const names = $("#noms-voix");
  function nameField(value = "") {
    const row = document.createElement("div");
    row.innerHTML = '<input maxlength="40" autocomplete="off" placeholder="First name"><button type="button" class="fermer" aria-label="Remove name"><svg class="ico" aria-hidden="true"><use href="icones.svg#fermer"/></svg></button>';
    const input = row.querySelector("input");
    input.value = value;
    input.setAttribute("aria-label", value ? "Edit " + value : "New speaker");
    row.querySelector("button").onclick = () => {
      const next = row.nextElementSibling || row.previousElementSibling;
      row.remove();
      (next?.querySelector("input") || $("#ajouter-voix")).focus();
    };
    names.append(row);
    return input;
  }
  function editNames(index=0) {
    names.replaceChildren();
    for (const name of enCours.equipe) nameField(name);
    if (!names.childElementCount) nameField();
    $("#erreur-voix").textContent = "";
    dlg.showModal();
    const input = names.children[index].querySelector("input");
    input.focus();
    input.select();
  }
  $("#ajouter-voix").onclick = () => nameField().focus();
  $("#modifier-voix").onclick = () => editNames();
  $("#annuler-voix").onclick = () => dlg.close();
  $("#form-voix").onsubmit = async e => {
    e.preventDefault();
    const edition = enCours;
    const equipe = [...names.querySelectorAll("input")].map(el => el.value.trim()).filter(Boolean);
    if (equipe.some(n => n.length > 40)) {
      $("#erreur-voix").textContent = "Keep each name under 41 characters.";
      return;
    }
    $("#sauver-voix").disabled = true;
    try {
      const r = await fetch("/api/album/speakers", { method: "PUT",
        body: JSON.stringify({ dossier: edition.dossier, nom: edition.vues.film, equipe }) });
      if (!r.ok) throw new Error();
      edition.equipe = (await r.json()).equipe;
      $("#sessions").children[editions.indexOf(edition)].querySelector(".noms").textContent = edition.equipe.join(", ");
      afficherVoix();
      dlg.close();
    } catch {
      $("#erreur-voix").textContent = "Could not save the names. Try again.";
    } finally { $("#sauver-voix").disabled = false; }
  };

  function montrer(edition, vue) {
    if (enCours === edition && vue === version) return;
    const position = enCours === edition ? film.currentTime : 0;
    const reprendre = enCours === edition && !film.paused;
    enCours = edition;
    version = vue;
    const nom = edition.vues[vue];
    if (root === document && !preview) {
      const selection = new URLSearchParams({ dossier: edition.dossier, film: edition.vues.film, view: vue });
      $(".to-settings").hash = "/album/settings?" + selection;
    }
    const url = "/api/album/video?" + new URLSearchParams({ dossier: edition.dossier, nom });
    $("#erreur").textContent = "";
    $("#titre-film").textContent = edition.titre;
    $("#details").textContent = date(edition);
    afficherVoix();
    $(".vues").hidden = Object.keys(edition.vues).length === 1;
    for (const b of vues) {
      b.hidden = !edition.vues[b.dataset.vue];
      b.setAttribute("aria-pressed", b.dataset.vue === vue);
    }
    $("#telecharger").href = url;
    $("#telecharger").download = nom;
    film.src = url;
    film.onloadedmetadata = () => {
      if (position) film.currentTime = Math.min(position, film.duration);
      if (reprendre && !root.hidden) film.play().catch(() => {});
    };
  }
  film.onerror = () => { $("#erreur").textContent = "This video is unavailable. Reload the album or try the download."; };
  for (const b of vues) b.onclick = () => montrer(enCours, b.dataset.vue);

  function renderAlbum(selected, initial=false) {
    $("#sessions").replaceChildren();
    $("#album-vide").hidden = editions.length > 0;
    $("#album").hidden = !editions.length;
    $("#compte").textContent = editions.length
      ? editions.length + (editions.length === 1 ? " recording" : " recordings")
      : "";
    if (!editions.length) {
      $("#album-vide").hidden = false;
      return;
    }
    $("#album").hidden = false;
    for (const e of editions) {
      const b = document.createElement("button");
      b.innerHTML = '<img loading="lazy" alt=""><b></b><small></small><span class="noms"></span>';
      b.querySelector("img").src = "/api/vignette?" + new URLSearchParams({ projet: e.dossier, t: e.photo });
      b.querySelector("b").textContent = e.titre;
      b.querySelector("small").textContent = date(e);
      b.querySelector(".noms").textContent = e.equipe.join(", ");
      b.onclick = () => {
        $("#sessions [aria-current]")?.removeAttribute("aria-current");
        b.setAttribute("aria-current", "true");
        montrer(e, enCours === e && e.vues[version] ? version : e.vues.together ? "together" : "film");
      };
      $("#sessions").append(b);
    }
    const index = editions.findIndex(e => e.dossier === selected.dossier && e.vues.film === selected.film);
    if (preview && index < 0) {
      $("#album").hidden = true;
      $("#compte").textContent = "This recording is unavailable. Open the album to see your other videos.";
      return;
    }
    $("#sessions").children[Math.max(0, index)].click();
    const view = initial && params.get("view");
    if (vues.some(b => b.dataset.vue === view) && enCours.vues[view]) montrer(enCours, view);
    if (view === "tags") $("#modifier-voix").click();
    if (view === "remove") $("#delete-record").click();
  }
  const confirmation = $("#dlg-record"), undo = $("#record-undo");
  let removed;
  $("#delete-record").onclick = () => {
    if (!enCours || preview) return;
    film.pause();
    $("#which-record").textContent = enCours.titre + " · " + date(enCours);
    $("#erreur-record").textContent = "";
    confirmation.showModal();
  };
  $("#cancel-record").onclick = () => confirmation.close();
  async function change(entry, restore=false) {
    const response = await fetch(restore ? "/api/album/restore" : "/api/album/recording", {
      method:restore ? "PUT" : "DELETE", headers:{"Content-Type":"application/json"},
      body:JSON.stringify({dossier:entry.edition.dossier,nom:entry.edition.vues.film,token:entry.token})
    });
    if (!response.ok) throw Error();
    return response.json();
  }
  $("#confirm-record").onclick = async () => {
    const entry = {edition:enCours, index:editions.indexOf(enCours)};
    const button = $("#confirm-record");
    button.disabled = true;
    try {
      entry.token = (await change(entry)).token;
      removed = entry;
      confirmation.close();
      film.removeAttribute("src");
      film.load();
      enCours = null;
      editions.splice(entry.index,1);
      const next = editions[Math.min(entry.index,editions.length-1)];
      if (root === document) history.replaceState(null,"","/album.html");
      renderAlbum({dossier:next?.dossier,film:next?.vues.film});
      undo.querySelector("span").textContent = "Recording deleted";
      undo.hidden = false;
      $("#undo-record").focus();
    } catch { $("#erreur-record").textContent = "Could not delete the recording. Please try again."; }
    finally {button.disabled=false;}
  };
  $("#undo-record").onclick = async () => {
    if (!removed) return;
    const entry = removed;
    $("#undo-record").disabled = $("#delete-record").disabled = true;
    try {
      await change(entry,true);
      editions.splice(entry.index,0,entry.edition);
      removed = null;
      undo.hidden = true;
      renderAlbum({dossier:entry.edition.dossier,film:entry.edition.vues.film});
      $("#sessions [aria-current]")?.focus();
    } catch { undo.querySelector("span").textContent="Unable to restore this recording."; }
    finally { $("#undo-record").disabled = $("#delete-record").disabled = false; }
  };
  async function chargerAlbum(initial = false) {
    try {
      const liste = (await (await fetch("/api/album")).json()).editions;
      const selected = initial ? {dossier: params.get("dossier"), film: params.get("film")}
        : {dossier: enCours?.dossier, film: enCours?.vues.film};
      // Keep the loaded video, playback position and view on a round trip through Library.
      editions = liste.map(e => enCours && e.dossier === enCours.dossier && e.vues.film === enCours.vues.film
        ? Object.assign(enCours, e) : e);
      renderAlbum(selected, initial);
    } catch {
      $("#compte").textContent = "Could not load the album. Check the studio is running and reload.";
    }
  }
  chargerAlbum(true);
  return chargerAlbum;
}

if (document.querySelector(".nav-album")) {
  const params = new URLSearchParams(location.search);
  const context = new URLSearchParams(params);
  for (const key of ["dossier", "film", "view", "preview", "find"]) context.delete(key);
  for (const link of document.querySelectorAll(".nav-album a")) {
    link.search = context.toString();
  }
  initialiserAlbum(document, params);
}
