/* Panel empresarial FleetFlow AI: ayudas "?", tema, menú móvil y confirmaciones. Sin dependencias externas. */
(function () {
  "use strict";
  var tip = null;

  function hide() { if (tip) { tip.remove(); tip = null; } }

  function show(btn) {
    hide();
    var text = btn.getAttribute("data-ff-tip");
    if (!text) return;
    tip = document.createElement("div");
    tip.className = "ff-tooltip";
    tip.setAttribute("role", "tooltip");
    tip.textContent = text;
    tip.dataset.owner = btn.getAttribute("aria-label") || "";
    document.body.appendChild(tip);
    var r = btn.getBoundingClientRect();
    var maxLeft = window.scrollX + document.documentElement.clientWidth - tip.offsetWidth - 8;
    tip.style.left = Math.max(8, Math.min(window.scrollX + r.left, maxLeft)) + "px";
    tip.style.top = window.scrollY + r.bottom + 8 + "px";
  }

  document.addEventListener("click", function (e) {
    var help = e.target.closest(".ff-help, .ff-mark");
    if (help) {
      e.preventDefault();
      show(help); // clic o toque siempre muestra (el hover previo no debe cerrarla); Escape o clic fuera la cierra
      return;
    }
    if (!e.target.closest(".ff-tooltip")) hide();

    var toggle = e.target.closest("[data-ff-toggle='sidebar']");
    if (toggle) {
      var sb = document.getElementById("sidebar");
      var open = sb.classList.toggle("hidden") === false;
      sb.classList.toggle("fixed", open); sb.classList.toggle("inset-y-0", open); sb.classList.toggle("z-40", open); sb.classList.toggle("flex", open);
      toggle.setAttribute("aria-expanded", String(open));
    }
    var copyBtn = e.target.closest("[data-ff-copy]");
    if (copyBtn) {
      var src = document.getElementById(copyBtn.getAttribute("data-ff-copy"));
      var label = copyBtn.textContent;
      var done = function () { copyBtn.textContent = "¡Copiado!"; setTimeout(function () { copyBtn.textContent = label; }, 2000); };
      if (navigator.clipboard && window.isSecureContext) {
        navigator.clipboard.writeText(src.value || src.textContent).then(done);
      } else { src.select(); document.execCommand("copy"); done(); }
    }
    var confirmBtn = e.target.closest("[data-ff-confirm]");
    if (confirmBtn && !window.confirm(confirmBtn.getAttribute("data-ff-confirm"))) { e.preventDefault(); }
  });
  document.addEventListener("mouseover", function (e) { var h = e.target.closest && e.target.closest(".ff-help, .ff-mark"); if (h) show(h); });
  document.addEventListener("mouseout", function (e) { if (e.target.closest && e.target.closest(".ff-help, .ff-mark")) hide(); });
  document.addEventListener("focusin", function (e) { if (e.target.classList && e.target.matches(".ff-help, .ff-mark")) show(e.target); });
  document.addEventListener("focusout", function (e) { if (e.target.classList && e.target.matches(".ff-help, .ff-mark")) hide(); });
  document.addEventListener("keydown", function (e) { if (e.key === "Escape") hide(); });

  // "Ver contraseña" en todo campo de contraseña. Al enviar vuelve a ocultarse.
  document.addEventListener("DOMContentLoaded", function () {
    document.querySelectorAll("input[type='password']").forEach(function (input) {
      var b = document.createElement("button");
      b.type = "button";
      b.className = "mt-1 text-sm font-semibold text-primary underline";
      var set = function (on) {
        input.type = on ? "text" : "password";
        b.textContent = on ? "Ocultar contraseña" : "Ver contraseña";
        b.setAttribute("aria-pressed", String(on));
      };
      set(false);
      b.addEventListener("click", function () { set(input.type === "password"); });
      if (input.form) input.form.addEventListener("submit", function () { set(false); });
      input.insertAdjacentElement("afterend", b);
    });
  });

  // Tema: aplica al instante y guarda la preferencia en el servidor (cookie).
  document.addEventListener("change", function (e) {
    if (!e.target.matches("[data-ff-theme]")) return;
    var v = e.target.value;
    if (v === "auto") { document.documentElement.removeAttribute("data-theme"); } else { document.documentElement.setAttribute("data-theme", v); }
    e.target.form.submit();
  });
})();
