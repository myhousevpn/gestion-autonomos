/* Gestión Autónomos — UI behaviour (vanilla JS, no build step). */
(function () {
  "use strict";

  // ---------- Tablas: nunca desbordan la página en pantallas pequeñas ----------
  document.querySelectorAll("main table.table").forEach(function (t) {
    if (t.closest(".table-responsive, .table-scroll, .table-stack, .modal")) return;
    var w = document.createElement("div");
    w.className = "table-responsive";
    t.parentNode.insertBefore(w, t);
    w.appendChild(t);
  });

  // ---------- Pestañas desplazables: la activa siempre a la vista ----------
  document.querySelectorAll(".nav.overflow-auto .nav-link.active").forEach(function (a) {
    var nav = a.closest(".nav");
    nav.scrollLeft = a.offsetLeft - (nav.clientWidth - a.offsetWidth) / 2;
  });

  // ---------- Tooltips ----------
  document.querySelectorAll('[data-bs-toggle="tooltip"]').forEach(function (el) {
    new bootstrap.Tooltip(el);
  });

  // ---------- Global document viewer ----------
  // Any element with data-doc="URL" opens the modal (PDF in iframe, image as <img>).
  var viewerEl = document.getElementById("docViewer");
  var viewer = viewerEl ? new bootstrap.Modal(viewerEl) : null;
  window.openDoc = function (url, title, isPdf, invoiceUrl) {
    if (!viewer) { window.open(url, "_blank"); return; }
    var body = document.getElementById("docViewerBody");
    body.innerHTML = "";
    var looksPdf = isPdf === true || isPdf === "1" || /\.pdf|\/pdf/i.test(url);
    if (looksPdf) {
      var f = document.createElement("iframe");
      f.src = url;
      f.title = title || "Documento";
      body.appendChild(f);
    } else {
      var img = document.createElement("img");
      img.src = url;
      img.alt = title || "Documento";
      body.appendChild(img);
    }
    document.getElementById("docViewerTitle").textContent = title || "Documento";
    document.getElementById("docViewerOpen").href = url;
    var inv = document.getElementById("docViewerInvoice");
    if (invoiceUrl) { inv.href = invoiceUrl; inv.classList.remove("d-none"); } else { inv.classList.add("d-none"); }
    viewer.show();
  };
  document.addEventListener("click", function (e) {
    var el = e.target.closest("[data-doc]");
    if (!el) return;
    e.preventDefault();
    e.stopPropagation();
    window.openDoc(el.dataset.doc, el.dataset.docTitle, el.dataset.docPdf, el.dataset.docInvoice);
  });
  if (viewerEl) viewerEl.addEventListener("hidden.bs.modal", function () {
    document.getElementById("docViewerBody").innerHTML = "";
  });

  // ---------- Clickable table rows ----------
  document.addEventListener("click", function (e) {
    var row = e.target.closest("tr[data-href]");
    if (!row || e.target.closest("a, button, input, form, select, label")) return;
    window.location = row.dataset.href;
  });

  // ---------- Varias sociedades en una cuenta ----------
  // Cada formulario lleva el titular con el que se pintó la página: aunque en otra pestaña se cambie de sociedad,
  // lo que se guarda aquí va a la sociedad que se está viendo.
  var holderMeta = document.querySelector('meta[name="titular"]');
  function stampHolder(form) {
    if (!holderMeta || (form.getAttribute("method") || "get").toLowerCase() !== "post") return;
    var f = form.querySelector('input[name="_titular"]');
    if (!f) {
      f = document.createElement("input");
      f.type = "hidden";
      f.name = "_titular";
      form.appendChild(f);
    }
    f.value = holderMeta.content;
  }
  document.querySelectorAll("form").forEach(stampHolder);
  document.addEventListener("submit", function (e) { stampHolder(e.target); }, true);
  document.querySelectorAll("select[data-autosubmit]").forEach(function (s) {
    s.addEventListener("change", function () { s.form.requestSubmit ? s.form.requestSubmit() : s.form.submit(); });
  });
  window.holderId = holderMeta ? holderMeta.content : "";

  // ---------- Confirm dialogs ----------
  document.addEventListener("submit", function (e) {
    var msg = e.target.dataset.confirm;
    if (msg && !window.confirm(msg)) e.preventDefault();
  });

  // ---------- Drag & drop upload zones ----------
  document.querySelectorAll(".dropzone").forEach(function (zone) {
    var input = zone.querySelector('input[type="file"]');
    var label = zone.querySelector(".dz-label");
    ["dragenter", "dragover"].forEach(function (ev) {
      zone.addEventListener(ev, function (e) { e.preventDefault(); zone.classList.add("drag"); });
    });
    ["dragleave", "drop"].forEach(function (ev) {
      zone.addEventListener(ev, function (e) { e.preventDefault(); zone.classList.remove("drag"); });
    });
    zone.addEventListener("drop", function (e) {
      if (input && e.dataTransfer.files.length) { input.files = e.dataTransfer.files; input.dispatchEvent(new Event("change")); }
    });
    if (input) input.addEventListener("change", function () {
      if (label) label.textContent = Array.from(input.files).map(function (f) { return f.name; }).join(", ") || label.dataset.default;
    });
  });

  // ---------- Euro formatting helper ----------
  window.fmtEur = function (n) {
    return new Intl.NumberFormat("es-ES", { style: "currency", currency: "EUR", useGrouping: "always" }).format(n || 0);
  };
})();
