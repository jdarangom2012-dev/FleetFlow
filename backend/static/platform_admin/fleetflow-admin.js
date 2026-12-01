/* Ayudas contextuales de la consola FleetFlow AI.
 * 1. Convierte cada texto de ayuda de un campo (`.help-block`) en un botón "?" junto a la
 *    etiqueta, enlazado con aria-describedby (el texto sigue visible bajo el campo).
 * 2. Muestra un tooltip accesible con clic, foco de teclado o cursor; Escape lo cierra.
 */
(function () {
  "use strict";
  var tip = null;

  function hide() {
    if (tip) { tip.remove(); tip = null; }
  }

  function show(btn) {
    hide();
    var text = btn.getAttribute("data-ff-tip");
    if (!text) return;
    tip = document.createElement("div");
    tip.className = "ff-tooltip";
    tip.setAttribute("role", "tooltip");
    tip.id = "ff-tooltip-active";
    tip.textContent = text;
    document.body.appendChild(tip);
    var r = btn.getBoundingClientRect();
    var left = Math.min(window.scrollX + r.left, window.scrollX + document.documentElement.clientWidth - tip.offsetWidth - 12);
    tip.style.left = Math.max(8, left) + "px";
    tip.style.top = window.scrollY + r.bottom + 8 + "px";
  }

  function decorate() {
    var n = 0;
    document.querySelectorAll(".form-group").forEach(function (group) {
      var help = group.querySelector(".help-block:not(.red):not(.text-red)");
      var label = group.querySelector("label");
      if (!help || !label || label.querySelector(".ff-help")) return;
      var text = help.textContent.trim();
      if (!text) return;
      n += 1;
      help.id = help.id || "ff-help-" + n;
      var btn = document.createElement("button");
      btn.type = "button";
      btn.className = "ff-help";
      btn.textContent = "?";
      btn.setAttribute("aria-label", "Ayuda: " + label.textContent.replace(":", "").trim());
      btn.setAttribute("aria-describedby", help.id);
      btn.setAttribute("data-ff-tip", text);
      label.classList.add("ff-label");
      label.appendChild(btn);
      var input = group.querySelector("input, select, textarea");
      if (input) input.setAttribute("aria-describedby", help.id);
    });
  }

  document.addEventListener("DOMContentLoaded", decorate);

  // "Ver contraseña" en todo campo de contraseña. Al enviar vuelve a ocultarse.
  document.addEventListener("DOMContentLoaded", function () {
    document.querySelectorAll("input[type='password']").forEach(function (input) {
      var b = document.createElement("button");
      b.type = "button";
      b.className = "btn btn-link btn-sm p-0 mt-1";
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
  document.addEventListener("click", function (e) {
    var btn = e.target.closest(".ff-help");
    if (btn) { e.preventDefault(); show(btn); return; }
    if (!e.target.closest(".ff-tooltip")) hide();
  });
  document.addEventListener("mouseover", function (e) {
    var btn = e.target.closest && e.target.closest(".ff-help");
    if (btn) show(btn);
  });
  document.addEventListener("mouseout", function (e) {
    if (e.target.closest && e.target.closest(".ff-help")) hide();
  });
  document.addEventListener("focusin", function (e) {
    if (e.target.classList && e.target.classList.contains("ff-help")) show(e.target);
  });
  document.addEventListener("focusout", function (e) {
    if (e.target.classList && e.target.classList.contains("ff-help")) hide();
  });
  document.addEventListener("keydown", function (e) { if (e.key === "Escape") hide(); });
})();
