/* Capa cartográfica del panel (ADR-018 y ADR-026). Las páginas usan solo FleetMap; cambiar de proveedor
 * (Google Maps, otro) es escribir otro adaptador con los mismos métodos. Proveedor actual: MapLibre.
 * El texto que escriben las personas se muestra siempre con textContent. */
(function () {
  "use strict";
  var COLORS = { reciente: "#087f5b", atrasado: "#b45309", desconectado: "#526575" };
  var LABELS = { reciente: "En línea", atrasado: "Con retraso", desconectado: "Sin señal" };

  function json(id) { var el = document.getElementById(id); return el ? JSON.parse(el.textContent) : null; }

  function circleRing(lat, lon, radius) {
    var out = [], n = 64, dLat = radius / 111320, dLon = radius / (111320 * Math.cos((lat * Math.PI) / 180));
    for (var i = 0; i <= n; i++) { var a = (2 * Math.PI * i) / n; out.push([lon + dLon * Math.cos(a), lat + dLat * Math.sin(a)]); }
    return out;
  }
  function fenceFeature(f) {
    var ring = f.kind === "CIRCULO" ? circleRing(f.lat, f.lon, f.radius) : f.ring.concat([f.ring[0]]);
    return { type: "Feature", properties: { name: f.name, active: f.active !== false }, geometry: { type: "Polygon", coordinates: [ring] } };
  }

  // ------------------------------------------------------ adaptador MapLibre
  function MapLibreAdapter(el) {
    maplibregl.setWorkerUrl(el.dataset.worker);
    this.map = new maplibregl.Map({
      container: el, center: [-75.5736, 6.2442], zoom: 11, attributionControl: { compact: false },
      style: { version: 8, sources: { base: { type: "raster", tiles: [el.dataset.tiles], tileSize: 256, maxzoom: 19, attribution: el.dataset.attribution } },
        layers: [{ id: "base", type: "raster", source: "base" }] }
    });
    this.map.addControl(new maplibregl.NavigationControl({ showCompass: false }));
    this.markers = {};
    this.ready = new Promise(function (ok) { this.map.once("load", ok); }.bind(this));
  }
  MapLibreAdapter.prototype = {
    setMarker: function (id, lat, lon, label, color, popup) {
      var m = this.markers[id];
      if (!m) {
        var el = document.createElement("div");
        el.className = "ff-marker";
        m = this.markers[id] = new maplibregl.Marker({ element: el, anchor: "bottom" }).setLngLat([lon, lat]).setPopup(new maplibregl.Popup({ offset: 32 })).addTo(this.map);
      }
      var node = m.getElement();
      node.textContent = label; node.style.background = color;
      m.setLngLat([lon, lat]); m.getPopup().setDOMContent(popup);
    },
    setShapes: function (id, features, fill) {
      var data = { type: "FeatureCollection", features: features }, map = this.map;
      return this.ready.then(function () {
        if (map.getSource(id)) { map.getSource(id).setData(data); return; }
        map.addSource(id, { type: "geojson", data: data });
        if (fill) map.addLayer({ id: id + "-f", type: "fill", source: id, paint: { "fill-color": fill, "fill-opacity": 0.15 } });
        map.addLayer({ id: id + "-l", type: "line", source: id, paint: { "line-color": fill || "#175cd3", "line-width": fill ? 2 : 4 } });
      });
    },
    fit: function (points) {
      if (!points.length) return;
      var b = points.reduce(function (x, p) { return x.extend(p); }, new maplibregl.LngLatBounds(points[0], points[0]));
      this.map.fitBounds(b, { padding: 50, maxZoom: 15, duration: 0 });
    },
    focus: function (id) { var m = this.markers[id]; if (m) { this.map.jumpTo({ center: m.getLngLat(), zoom: 15 }); if (!m.getPopup().isOpen()) m.togglePopup(); } },
    onClick: function (fn) { this.map.on("click", function (e) { fn(e.lngLat.lat, e.lngLat.lng); }); },
    onFail: function (fn) { this.map.on("error", fn); }
  };

  function open(el) {
    try {
      var a = new MapLibreAdapter(el), warned = false;
      a.onFail(function () {
        if (warned) return;
        warned = true;
        var n = document.getElementById("map-notice");
        if (n) n.textContent = "El fondo del mapa no cargó. Las posiciones siguen en la lista.";
      });
      return a;
    } catch (e) {
      el.textContent = "Este navegador no puede mostrar el mapa. Usa la lista de vehículos.";
      return null;
    }
  }

  function time(iso) { return new Date(iso).toLocaleString("es-CO", { timeZone: "America/Bogota", dateStyle: "short", timeStyle: "medium" }); }
  function line(parent, text, strong) { var p = document.createElement(strong ? "strong" : "div"); p.textContent = text; parent.appendChild(p); }
  function age(v) { var s = (Date.now() - new Date(v.captured_at)) / 1000; return s <= 90 ? "reciente" : s <= 300 ? "atrasado" : "desconectado"; }

  // ------------------------------------------------------------ mapa en vivo
  function live(root) {
    var map = open(document.getElementById("map")), list = document.getElementById("vehicle-list"), status = document.getElementById("live-status");
    var vehicles = {}, retry = 1000, socket = null, poll = null;
    if (map) map.setShapes("fences", (json("fences-data") || []).map(fenceFeature), "#6941c6");

    function popup(v) {
      var d = document.createElement("div");
      d.className = "ff-popup";
      line(d, v.plate, true); line(d, v.driver); line(d, "Servicio " + v.service + " · " + v.service_status);
      line(d, (v.speed_kmh === null ? "Velocidad sin dato" : v.speed_kmh + " km/h") + " · precisión " + v.accuracy + " m"); line(d, time(v.captured_at));
      return d;
    }
    function draw() {
      list.replaceChildren();
      var keys = Object.keys(vehicles).sort(function (a, b) { return vehicles[a].plate.localeCompare(vehicles[b].plate); });
      keys.forEach(function (k) {
        var v = vehicles[k], f = age(v);
        if (map) map.setMarker(k, v.lat, v.lon, v.plate, COLORS[f], popup(v));
        var li = document.createElement("li"), b = document.createElement("button");
        b.type = "button"; b.className = "ff-vehicle";
        line(b, v.plate, true);
        line(b, (f === "reciente" ? "● " : f === "atrasado" ? "◐ " : "○ ") + LABELS[f] + (v.in_trip ? "" : " · viaje terminado"));
        line(b, v.driver + " · " + (v.speed_kmh === null ? "—" : v.speed_kmh + " km/h")); line(b, time(v.captured_at));
        b.addEventListener("click", function () { if (map) map.focus(k); });
        li.appendChild(b); list.appendChild(li);
      });
      document.getElementById("no-vehicles").hidden = keys.length > 0;
    }
    function put(v) { var old = vehicles[v.vehicle_id]; if (!old || new Date(v.captured_at) >= new Date(old.captured_at)) vehicles[v.vehicle_id] = v; }
    function load(vs, fit) { vs.forEach(put); draw(); if (fit && map) map.fit(vs.map(function (v) { return [v.lon, v.lat]; })); }

    function startPolling() {
      if (poll) return;
      var tick = function () {
        fetch(root.dataset.positions, { credentials: "same-origin" }).then(function (r) {
          if (r.ok && !r.redirected) return r.json().then(function (d) { load(d.vehicles); });
        }).catch(function () {});
      };
      poll = setInterval(tick, 20000); tick();
    }
    function stopPolling() { clearInterval(poll); poll = null; }
    function connect() {
      fetch(root.dataset.ticket, { method: "POST", credentials: "same-origin", headers: { "X-CSRFToken": root.dataset.csrf } })
        .then(function (r) { if (!r.ok || r.redirected) throw new Error(String(r.status)); return r.json(); })
        .then(function (d) {
          socket = new WebSocket((location.protocol === "https:" ? "wss://" : "ws://") + location.host + "/ws/fleet?ticket=" + encodeURIComponent(d.ticket));
          socket.onmessage = function (e) {
            var m = JSON.parse(e.data);
            if (m.type === "snapshot") { retry = 1000; stopPolling(); status.textContent = "● En vivo"; load(m.vehicles); }
            else if (m.type === "position") load([m.vehicle]);
          };
          socket.onclose = again;
        }).catch(again);
    }
    function again() {
      status.textContent = "◐ Reconectando. Se actualiza cada 20 segundos.";
      startPolling();
      setTimeout(connect, retry + Math.random() * 1000);
      retry = Math.min(retry * 2, 60000);
    }
    load(json("vehicles-data") || [], true);
    connect();
    setInterval(draw, 15000); // el color depende del tiempo transcurrido
  }

  // --------------------------------------------------------------- historial
  function history() {
    var data = json("history-data"), map = data && open(document.getElementById("map")); // sin consulta aún no hay mapa
    if (!map) return;
    map.setShapes("fences", (json("fences-data") || []).map(fenceFeature), "#6941c6");
    var all = [];
    map.setShapes("track", data.trips.map(function (t) {
      var pts = t.points.filter(function (p) { return !p.low_accuracy; }).map(function (p) { return [p.lon, p.lat]; });
      all = all.concat(pts);
      return { type: "Feature", properties: {}, geometry: { type: "LineString", coordinates: pts.length > 1 ? pts : pts.concat(pts) } };
    }).filter(function (f) { return f.geometry.coordinates.length > 1; }));
    data.trips.forEach(function (t, i) {
      var ends = [["Inicio", t.points[0], "#087f5b"], ["Fin", t.points[t.points.length - 1], "#b42318"]];
      ends.forEach(function (x) { var d = document.createElement("div"); line(d, x[0], true); line(d, time(x[1].at)); map.setMarker(x[0] + i, x[1].lat, x[1].lon, x[0], x[2], d); });
    });
    map.fit(all);
  }

  // --------------------------------------------------------------- geocercas
  function fences() {
    var map = open(document.getElementById("map")), list = json("fences-data") || [];
    if (!map) return;
    map.setShapes("fences", list.map(fenceFeature), "#6941c6");
    map.fit(list.reduce(function (o, f) { return o.concat(fenceFeature(f).geometry.coordinates[0]); }, []));
    var lat = document.getElementById("id_latitude"), lon = document.getElementById("id_longitude"), rad = document.getElementById("id_radius_m");
    if (!lat) return;
    function preview() {
      var a = parseFloat(lat.value), o = parseFloat(lon.value), r = parseFloat(rad.value);
      if (isFinite(a) && isFinite(o) && r > 0) map.setShapes("draft", [fenceFeature({ kind: "CIRCULO", lat: a, lon: o, radius: r, name: "" })], "#087f5b");
    }
    map.onClick(function (a, o) { lat.value = a.toFixed(6); lon.value = o.toFixed(6); if (!rad.value) rad.value = 200; preview(); });
    [lat, lon, rad].forEach(function (i) { i.addEventListener("input", preview); });
    preview();
  }

  document.addEventListener("DOMContentLoaded", function () {
    var root = document.querySelector("[data-fleetmap]");
    if (root) ({ live: live, history: history, fences: fences })[root.dataset.fleetmap](root);
  });
})();
