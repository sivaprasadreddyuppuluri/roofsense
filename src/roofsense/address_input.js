// RoofSense address field: a text input with Google address suggestions that
// the homeowner can browse with the mouse or the keyboard (ARIA combobox).
//
// The browser only handles typing and highlighting. Suggestions come from
// Python (server key), so the Google key never reaches the browser.
//
// JS -> Python:
//   state   "query":     the text, sent after a short pause in typing
//   trigger "chosen":    {place_id, text} - the homeowner picked a suggestion
//   trigger "submitted": the text - Enter without a highlighted suggestion
// Python -> JS (data): label, placeholder, query (initial text), suggestions and
//   for_query (the text they were found for, so stale lists can be ignored).

const DEBOUNCE_MS = 300

const CSS = `
.rs-address { font-family: inherit; color: var(--st-text-color); }
.rs-address label { display: block; font-size: 0.875rem; margin-bottom: 0.25rem; }
.rs-address input {
  box-sizing: border-box; width: 100%; height: 2.5rem; padding: 0 0.75rem;
  font: inherit; color: inherit; background: var(--st-secondary-background-color);
  border: 1px solid var(--st-widget-border-color, transparent);
  border-radius: var(--st-base-radius, 0.5rem); outline: none;
}
.rs-address input:focus { border-color: var(--st-primary-color); }
.rs-address ul {
  list-style: none; margin: 0.5rem 0 0; padding: 0.25rem;
  border: 1px solid var(--st-border-color); border-radius: var(--st-base-radius, 0.5rem);
  background: var(--st-background-color);
}
.rs-address li {
  display: flex; gap: 0.5rem; align-items: center; padding: 0.5rem 0.75rem;
  border-radius: calc(var(--st-base-radius, 0.5rem) - 2px); cursor: pointer;
}
.rs-address li[aria-selected="true"] { background: var(--st-secondary-background-color); }
.rs-address li svg { flex: none; opacity: 0.7; }
.rs-address .rs-hint { font-size: 0.75rem; color: #5b6472; margin: 0.25rem 0 0 0.25rem; }
`

const PIN_SVG =
  '<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">' +
  '<path fill="currentColor" d="M12 2a7 7 0 0 0-7 7c0 5.25 7 13 7 13s7-7.75 7-13a7 7 0 0 0-7-7Zm0 ' +
  '9.5A2.5 2.5 0 1 1 12 6.5a2.5 2.5 0 0 1 0 5Z"/></svg>'

function build(parentElement, data) {
  const style = document.createElement("style")
  style.textContent = CSS
  const root = document.createElement("div")
  root.className = "rs-address"
  root.innerHTML =
    '<label for="rs-address-input"></label>' +
    '<input id="rs-address-input" type="text" role="combobox" autocomplete="off" ' +
    'aria-autocomplete="list" aria-expanded="false" aria-controls="rs-address-list" />' +
    '<ul id="rs-address-list" role="listbox" hidden></ul>' +
    '<div class="rs-hint" hidden>Use ↑ ↓ to choose, Enter to select, Esc to close</div>'
  parentElement.append(style, root)

  const ui = {
    root,
    input: root.querySelector("input"),
    list: root.querySelector("ul"),
    hint: root.querySelector(".rs-hint"),
    suggestions: [],
    active: -1, // index of the highlighted suggestion, -1 for none
    open: false,
    timer: null,
  }
  root.querySelector("label").textContent = data.label
  ui.input.placeholder = data.placeholder
  ui.input.value = data.query || ""

  ui.input.oninput = () => {
    ui.open = true
    ui.active = -1
    clearTimeout(ui.timer)
    ui.timer = setTimeout(() => ui.setStateValue("query", ui.input.value), DEBOUNCE_MS)
    render(ui)
  }
  ui.input.onkeydown = (e) => onKey(ui, e)
  ui.input.onfocus = () => {
    ui.open = true
    render(ui)
  }
  ui.input.onblur = () => {
    ui.open = false
    render(ui)
  }
  return ui
}

function onKey(ui, e) {
  const n = ui.suggestions.length
  if (e.key === "ArrowDown" && n) {
    e.preventDefault()
    ui.open = true
    ui.active = (ui.active + 1) % n
  } else if (e.key === "ArrowUp" && n) {
    e.preventDefault()
    ui.open = true
    ui.active = ui.active <= 0 ? n - 1 : ui.active - 1
  } else if (e.key === "Enter") {
    e.preventDefault()
    if (ui.open && ui.active >= 0) {
      choose(ui, ui.active)
    } else {
      clearTimeout(ui.timer)
      ui.setStateValue("query", ui.input.value)
      ui.setTriggerValue("submitted", ui.input.value)
    }
    return
  } else if (e.key === "Escape") {
    ui.open = false
    ui.active = -1
  } else {
    return
  }
  render(ui)
}

function choose(ui, index) {
  const s = ui.suggestions[index]
  if (!s) return
  clearTimeout(ui.timer)
  ui.input.value = s.text
  ui.open = false
  ui.active = -1
  render(ui)
  ui.setStateValue("query", s.text)
  ui.setTriggerValue("chosen", { place_id: s.place_id, text: s.text })
}

// Rebuild the options - only when the suggestions change.
function buildList(ui) {
  ui.list.replaceChildren(
    ...ui.suggestions.map((s, i) => {
      const li = document.createElement("li")
      li.id = "rs-address-option-" + i
      li.setAttribute("role", "option")
      li.innerHTML = PIN_SVG
      li.append(document.createTextNode(s.text))
      li.onmousedown = (e) => e.preventDefault() // keep focus in the input
      li.onclick = () => choose(ui, i)
      li.onmouseenter = () => {
        ui.active = i
        render(ui)
      }
      return li
    })
  )
}

// Show or hide the list and mark the highlighted option.
function render(ui) {
  const show = ui.open && ui.suggestions.length > 0
  ui.list.hidden = !show
  ui.hint.hidden = !show
  ui.input.setAttribute("aria-expanded", String(show))
  Array.from(ui.list.children).forEach((li, i) =>
    li.setAttribute("aria-selected", String(i === ui.active))
  )
  if (show && ui.active >= 0) {
    ui.input.setAttribute("aria-activedescendant", "rs-address-option-" + ui.active)
    ui.list.children[ui.active].scrollIntoView({ block: "nearest" })
  } else {
    ui.input.removeAttribute("aria-activedescendant")
  }
}

export default function (component) {
  const { data, parentElement, setStateValue, setTriggerValue } = component
  const ui = parentElement.__rsAddress || (parentElement.__rsAddress = build(parentElement, data))
  // The latest run's callbacks.
  ui.setStateValue = setStateValue
  ui.setTriggerValue = setTriggerValue

  // Only take suggestions for what is in the field now; while the homeowner
  // keeps typing, the previous list stays until the new one arrives.
  if (data.for_query === ui.input.value.trim()) {
    const changed = JSON.stringify(data.suggestions) !== JSON.stringify(ui.suggestions)
    if (changed) {
      ui.suggestions = data.suggestions
      ui.active = -1
      buildList(ui)
    }
    render(ui)
  }
}
