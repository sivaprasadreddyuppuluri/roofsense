// RoofSense roof map: Google Maps JavaScript API satellite map as a Streamlit
// custom component (v2).
//
// Python -> JS (data, every run): browser key, start view, layers to draw.
// JS -> Python (triggers, one run each):
//   "click":   {lat, lng}       - the homeowner clicked the map (not while drawing)
//   "outline": [{lat, lng}, ...] - the homeowner finished drawing a roof outline
// JS -> Python (state, kept across runs):
//   "failed":  true             - the map couldn't load (script blocked or key rejected)
//
// The map is created once per component instance and reused on later runs, so
// the homeowner's zoom and position survive reruns.

const PENTAGON_SVG =
  '<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true">' +
  '<path d="M12 2 22 9.5 18.2 21H5.8L2 9.5z" fill="currentColor"/></svg>'

function loadGoogleMaps(key) {
  if (window.google?.maps?.importLibrary) return Promise.resolve()
  if (!window.__roofsenseMapsLoading) {
    window.__roofsenseMapsLoading = new Promise((resolve, reject) => {
      window.__roofsenseMapsReady = resolve
      const script = document.createElement("script")
      script.src =
        "https://maps.googleapis.com/maps/api/js?key=" +
        encodeURIComponent(key) +
        "&v=weekly&loading=async&callback=__roofsenseMapsReady"
      script.async = true
      script.onerror = () => reject(new Error("Could not load Google Maps"))
      document.head.appendChild(script)
    })
  }
  return window.__roofsenseMapsLoading
}

// An HTML element pinned to a map position (labels, arrows, drawing corners).
function makeHtmlMarkerClass() {
  return class HtmlMarker extends google.maps.OverlayView {
    constructor(position, element, interactive = false) {
      super()
      this.position = position
      this.element = element
      this.interactive = interactive
    }
    onAdd() {
      this.element.style.position = "absolute"
      const pane = this.interactive
        ? this.getPanes().overlayMouseTarget
        : this.getPanes().overlayLayer
      if (this.interactive) {
        google.maps.OverlayView.preventMapHitsAndGesturesFrom(this.element)
      }
      pane.appendChild(this.element)
    }
    draw() {
      const p = this.getProjection().fromLatLngToDivPixel(this.position)
      if (!p) return
      this.element.style.left = p.x + "px"
      this.element.style.top = p.y + "px"
    }
    onRemove() {
      this.element.remove()
    }
  }
}

function faceMarkerElement(m) {
  const el = document.createElement("div")
  el.style.cssText =
    "transform:translate(-50%,-50%);display:flex;flex-direction:column;" +
    "align-items:center;pointer-events:none;"
  const symbol = document.createElement("div")
  symbol.textContent = m.directional ? "⬆" : "●"
  symbol.style.cssText =
    `transform:rotate(${m.rotation}deg);font-size:22px;line-height:22px;` +
    `color:${m.colour};text-shadow:0 0 3px #000,0 0 3px #000;`
  const label = document.createElement("div")
  label.textContent = m.label
  label.style.cssText =
    "background:rgba(0,0,0,.7);color:#fff;font:600 11px sans-serif;" +
    `padding:1px 5px;border-radius:3px;white-space:nowrap;border:1px solid ${m.colour};`
  el.append(symbol, label)
  return el
}

function clickDotElement() {
  const el = document.createElement("div")
  el.style.cssText =
    "transform:translate(-50%,-50%);width:10px;height:10px;border-radius:50%;" +
    "background:#ef4444;border:2px solid #fff;pointer-events:none;"
  return el
}

function cornerElement(isFirst) {
  const el = document.createElement("div")
  const size = isFirst ? 16 : 10
  el.style.cssText =
    `transform:translate(-50%,-50%);width:${size}px;height:${size}px;` +
    "border-radius:50%;background:#fff;border:2px solid #111827;" +
    (isFirst ? "cursor:pointer;" : "pointer-events:none;")
  if (isFirst) el.title = "Click to finish the outline"
  return el
}

function controlButton(html, title) {
  const button = document.createElement("button")
  button.type = "button"
  button.innerHTML = html
  button.title = title
  button.setAttribute("aria-label", title)
  button.style.cssText =
    "margin:10px;height:40px;min-width:40px;padding:0 10px;display:flex;gap:6px;" +
    "align-items:center;justify-content:center;background:#fff;color:#111827;" +
    "border:0;border-radius:8px;box-shadow:0 1px 4px rgba(0,0,0,.3);" +
    "font:500 14px sans-serif;cursor:pointer;"
  return button
}

async function createMap(el, data) {
  // The latest run's setTriggerValue, stored on the element by the default export.
  const setTriggerValue = (name, value) => el.__setTriggerValue(name, value)
  await loadGoogleMaps(data.browser_key)
  const { Map, Polygon, Polyline } = await google.maps.importLibrary("maps")
  const HtmlMarker = makeHtmlMarkerClass()

  const map = new Map(el, {
    center: data.center,
    zoom: data.zoom,
    mapTypeId: "satellite",
    tilt: 0,
    streetViewControl: false,
    mapTypeControl: false,
    fullscreenControl: false,
    rotateControl: false,
    clickableIcons: false,
  })

  const ctx = { map, HtmlMarker, Polygon, Polyline, overlays: [], drawing: null }

  // --- Drawing a roof outline -------------------------------------------------
  const drawButton = controlButton(PENTAGON_SVG, "Draw a missing roof")
  const finishButton = controlButton("Finish", "Finish the outline")
  const hint = document.createElement("div")
  hint.style.cssText =
    "margin:10px;padding:8px 12px;background:rgba(17,24,39,.85);color:#fff;" +
    "border-radius:8px;font:500 13px sans-serif;display:none;"
  finishButton.style.display = "none"
  map.controls[google.maps.ControlPosition.TOP_LEFT].push(drawButton)
  map.controls[google.maps.ControlPosition.TOP_LEFT].push(finishButton)
  map.controls[google.maps.ControlPosition.TOP_CENTER].push(hint)

  function updateDrawingUi() {
    const d = ctx.drawing
    drawButton.innerHTML = d ? "Cancel" : PENTAGON_SVG
    drawButton.title = d ? "Cancel drawing (Esc)" : "Draw a missing roof"
    finishButton.style.display = d && d.corners.length >= 3 ? "flex" : "none"
    hint.style.display = d ? "block" : "none"
    if (d) {
      hint.textContent =
        d.corners.length < 3
          ? "Click each corner of the roof"
          : "Click the first corner (or Finish) to close the outline"
    }
    map.setOptions({ draggableCursor: d ? "crosshair" : null })
  }

  function stopDrawing() {
    const d = ctx.drawing
    if (!d) return
    d.shape.setMap(null)
    d.rubberBand.setMap(null)
    d.cornerMarkers.forEach((m) => m.setMap(null))
    ctx.drawing = null
    updateDrawingUi()
  }

  function finishDrawing() {
    const d = ctx.drawing
    if (!d || d.corners.length < 3) return
    const corners = d.corners.map((c) => ({ lat: c.lat(), lng: c.lng() }))
    stopDrawing()
    setTriggerValue("outline", corners)
  }

  function startDrawing() {
    const style = { strokeColor: "#ffffff", strokeWeight: 2, clickable: false }
    ctx.drawing = {
      corners: [],
      cornerMarkers: [],
      shape: new Polygon({ ...style, fillColor: "#ffffff", fillOpacity: 0.2, map }),
      rubberBand: new Polyline({ ...style, strokeOpacity: 0.7, map }),
    }
    updateDrawingUi()
  }

  function addCorner(latLng) {
    const d = ctx.drawing
    const isFirst = d.corners.length === 0
    d.corners.push(latLng)
    d.shape.setPath(d.corners)
    const element = cornerElement(isFirst)
    if (isFirst) {
      element.addEventListener("click", (e) => {
        e.stopPropagation()
        finishDrawing()
      })
    }
    const marker = new HtmlMarker(latLng, element, isFirst)
    marker.setMap(map)
    d.cornerMarkers.push(marker)
    updateDrawingUi()
  }

  drawButton.addEventListener("click", () =>
    ctx.drawing ? stopDrawing() : startDrawing()
  )
  finishButton.addEventListener("click", finishDrawing)
  el.addEventListener("keydown", (e) => {
    if (e.key === "Escape") stopDrawing()
  })

  map.addListener("mousemove", (e) => {
    const d = ctx.drawing
    if (!d || d.corners.length === 0) return
    d.rubberBand.setPath([d.corners[d.corners.length - 1], e.latLng])
  })

  map.addListener("click", (e) => {
    if (ctx.drawing) {
      addCorner(e.latLng)
    } else {
      setTriggerValue("click", { lat: e.latLng.lat(), lng: e.latLng.lng() })
    }
  })

  return ctx
}

function renderLayers(ctx, data) {
  ctx.overlays.forEach((o) => o.setMap(null))
  ctx.overlays = []
  const layers = data.layers

  for (const outline of layers.outlines) {
    ctx.overlays.push(
      new ctx.Polygon({
        paths: outline.points,
        strokeColor: outline.colour,
        strokeWeight: 2,
        fillColor: outline.colour,
        fillOpacity: 0.15,
        clickable: false,
        map: ctx.map,
      })
    )
  }
  for (const m of layers.markers) {
    const marker = new ctx.HtmlMarker({ lat: m.lat, lng: m.lng }, faceMarkerElement(m))
    marker.setMap(ctx.map)
    ctx.overlays.push(marker)
  }
  if (layers.click) {
    const dot = new ctx.HtmlMarker(layers.click, clickDotElement())
    dot.setMap(ctx.map)
    ctx.overlays.push(dot)
  }
}

// Google reports a rejected key only once per page load, through this global hook.
// Remember it, so maps created later (after an address change) know it too.
window.gm_authFailure = () => {
  console.error(
    "RoofSense map: Google Maps rejected the browser key. Check that the Maps " +
      "JavaScript API is enabled and allowed for this key and website."
  )
  window.__roofsenseAuthFailed = true
  window.__roofsenseFail?.()
}

export default async function (component) {
  const { data, parentElement, setTriggerValue, setStateValue } = component
  let el = parentElement.querySelector(".roofsense-map")
  if (!el) {
    el = document.createElement("div")
    el.className = "roofsense-map"
    el.tabIndex = 0 // so Esc reaches the map while drawing
    el.style.cssText = `height:${data.height}px;width:100%;border-radius:12px;`
    parentElement.appendChild(el)
  }
  // The map couldn't load: say so in its place and tell Python, once (it's state,
  // kept across runs). The placeholder is no longer a keyboard stop.
  const fail = () => {
    if (el.__failed) return
    el.__failed = true
    el.textContent = "Map unavailable"
    el.removeAttribute("tabindex")
    setStateValue("failed", true)
  }
  el.__setTriggerValue = setTriggerValue
  window.__roofsenseFail = fail // the current map's
  if (window.__roofsenseAuthFailed) return fail()
  if (!el.__ready) el.__ready = createMap(el, data)
  let map
  try {
    map = await el.__ready
  } catch (err) {
    console.error("RoofSense map: could not load", err)
    return fail()
  }
  try {
    renderLayers(map, data)
  } catch (err) {
    // A drawing problem on a working map: keep the map, don't switch to the fallback.
    console.error("RoofSense map: could not draw", err)
  }
}
