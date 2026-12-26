// Walk the DOM and emit the accessibility tree as a flat list in document order.
// Roles follow HTML-AAM implicit roles with an explicit role attribute winning.
// Names follow a reduced accname algorithm: aria-labelledby, aria-label, native
// label, text content, title, placeholder. Each emitted element is stamped with
// data-sra-ref so a later action can target exactly the element named here.
// With "repair", clickable elements without a role become buttons and missing names are guessed
// from the words nearby. A guess is marked as one.
(repair) => {
  const INPUT_ROLES = {
    button: "button", submit: "button", reset: "button", image: "button",
    checkbox: "checkbox", radio: "radio", range: "slider", number: "spinbutton",
    search: "searchbox", file: "upload",
    text: "textbox", email: "textbox", tel: "textbox", url: "textbox", password: "textbox",
    date: "textbox", time: "textbox", "datetime-local": "textbox", month: "textbox",
    week: "textbox", color: "button",
  };
  const TAG_ROLES = {
    button: "button", textarea: "textbox", nav: "navigation", main: "main", aside: "complementary",
    h1: "heading", h2: "heading", h3: "heading", h4: "heading", h5: "heading", h6: "heading",
    img: "img", table: "table", ul: "list", ol: "list", li: "listitem", dialog: "dialog",
    details: "group", summary: "button", fieldset: "group", p: "paragraph", td: "cell",
    th: "columnheader", article: "article", hr: "separator", output: "status",
    progress: "progressbar", meter: "meter",
  };
  const SKIP_TAGS = new Set(["script", "style", "noscript", "template", "head", "meta", "link",
    "title", "svg", "path", "br", "wbr"]);
  const TEXT_ROLES = new Set(["paragraph", "listitem", "cell", "columnheader", "rowheader"]);

  const root = document.documentElement;
  const CONTROLS = "a[href], button, input:not([type=hidden]), select, textarea, summary, [role]";

  // Elements that react to a click but are not marked as controls, innermost ones only.
  const clickable = new Set();
  function reacts(el) {
    if (el.hasAttribute("onclick") || (el.hasAttribute("tabindex") && el.tabIndex >= 0)) return true;
    return getComputedStyle(el).cursor === "pointer" && getComputedStyle(el.parentElement).cursor !== "pointer";
  }
  if (repair && document.body) {
    for (const el of document.body.querySelectorAll("div, span, li, td, p, img, i, b, a:not([href])")) {
      if (el.closest("a[href], button, label, select, [role]") || el.querySelector(CONTROLS)) continue;
      if (reacts(el) && !isHidden(el)) clickable.add(el);
    }
    for (const el of Array.from(clickable)) {
      for (let p = el.parentElement; p; p = p.parentElement) clickable.delete(p);
    }
  }
  const holdsClickable = new Set();
  for (const c of clickable) for (let p = c.parentElement; p && !holdsClickable.has(p); p = p.parentElement) holdsClickable.add(p);
  function hasControls(el) { return !!el.querySelector(CONTROLS) || holdsClickable.has(el); }
  let next = parseInt(root.dataset.sraNext || "1", 10);
  const nodes = [];

  function text(el) {
    let out = "";
    for (const child of el.childNodes) {
      if (child.nodeType === Node.TEXT_NODE) out += child.nodeValue;
      else if (child.nodeType === Node.ELEMENT_NODE) {
        const t = child.tagName.toLowerCase();
        if (SKIP_TAGS.has(t) || isHidden(child)) continue;
        if (t === "img") out += " " + (child.getAttribute("alt") || "") + " ";
        else if (child.getAttribute("aria-label")) out += " " + child.getAttribute("aria-label") + " ";
        else out += " " + text(child) + " ";
      }
    }
    return out;
  }
  function clean(s) { return (s || "").replace(/\s+/g, " ").trim(); }
  function isHidden(el) {
    if (el.hidden || el.getAttribute("aria-hidden") === "true") return true;
    if (el.tagName.toLowerCase() === "input" && el.type === "hidden") return true;
    const cs = getComputedStyle(el);
    return cs.display === "none" || cs.visibility === "hidden";
  }
  function role(el) {
    const explicit = el.getAttribute("role");
    if (explicit) return explicit.trim().split(/\s+/)[0];
    const tag = el.tagName.toLowerCase();
    if (tag === "a") return el.hasAttribute("href") ? "link" : null;
    if (tag === "input" && el.list) return "combobox"; // a text field with suggestions
    if (tag === "input") return INPUT_ROLES[(el.getAttribute("type") || "text").toLowerCase()] || "textbox";
    if (tag === "select") return (el.multiple || el.size > 1) ? "listbox" : "combobox";
    if (tag === "header") return el.closest("article, section, main, nav, aside") ? null : "banner";
    if (tag === "footer") return el.closest("article, section, main, nav, aside") ? null : "contentinfo";
    if (tag === "form") return hasName(el) ? "form" : "form_unnamed";
    if (tag === "section") return hasName(el) ? "region" : null;
    if (clickable.has(el)) return "button";
    if (tag === "img") return el.getAttribute("alt") === "" ? null : "img";
    return TAG_ROLES[tag] || null;
  }
  function hasName(el) {
    return el.hasAttribute("aria-label") || el.hasAttribute("aria-labelledby");
  }
  function labelFor(el) {
    const tag = el.tagName.toLowerCase();
    if (["input", "select", "textarea", "meter", "progress", "output"].includes(tag)) {
      let s = "";
      if (el.labels) for (const l of el.labels) s += " " + text(l);
      if (clean(s)) return s;
    }
    if (tag === "fieldset") { const lg = el.querySelector(":scope > legend"); if (lg) return text(lg); }
    if (tag === "table") { const c = el.querySelector(":scope > caption"); if (c) return text(c); }
    if (tag === "figure") { const c = el.querySelector("figcaption"); if (c) return text(c); }
    if (tag === "details") { const s = el.querySelector(":scope > summary"); if (s) return text(s); }
    if (tag === "img") return el.getAttribute("alt") || "";
    if (tag === "input") {
      const t = (el.getAttribute("type") || "text").toLowerCase();
      if (["button", "submit", "reset"].includes(t)) return el.value || (t === "submit" ? "Submit" : t === "reset" ? "Reset" : "");
      if (t === "image") return el.getAttribute("alt") || el.value || "";
    }
    return null;
  }
  function name(el, r) {
    const by = el.getAttribute("aria-labelledby");
    if (by) {
      const s = by.split(/\s+/).map(id => { const t = document.getElementById(id); return t ? text(t) : ""; }).join(" ");
      if (clean(s)) return clean(s);
    }
    const al = el.getAttribute("aria-label");
    if (al && clean(al)) return clean(al);
    const native = labelFor(el);
    if (native !== null && clean(native)) return clean(native);
    const tag = el.tagName.toLowerCase();
    const fromContent = ["a", "button", "summary", "h1", "h2", "h3", "h4", "h5", "h6", "li", "p", "td",
      "th", "dt", "dd", "figcaption", "caption", "label", "legend", "option"].includes(tag)
      || ["button", "link", "heading", "tab", "menuitem", "option", "cell", "columnheader",
        "rowheader", "listitem", "paragraph", "switch", "checkbox", "radio", "menuitemcheckbox",
        "menuitemradio", "treeitem", "gridcell"].includes(r);
    if (fromContent) { const s = clean(text(el)); if (s) return s; }
    const title = el.getAttribute("title");
    if (title && clean(title)) return clean(title);
    const ph = el.getAttribute("placeholder");
    if (ph && clean(ph)) return clean(ph);
    return "";
  }
  function states(el, r) {
    const out = [];
    const tag = el.tagName.toLowerCase();
    if (el.disabled || el.getAttribute("aria-disabled") === "true") out.push("disabled");
    if (el.required || el.getAttribute("aria-required") === "true") out.push("required");
    if (el.readOnly || el.getAttribute("aria-readonly") === "true") out.push("read only");
    if (el.getAttribute("aria-invalid") === "true") out.push("invalid");
    if (["checkbox", "radio", "switch", "menuitemcheckbox", "menuitemradio"].includes(r)) {
      const ac = el.getAttribute("aria-checked");
      const checked = ac !== null ? ac === "true" : !!el.checked;
      out.push(checked ? "checked" : "not checked");
    }
    if (el.hasAttribute("aria-pressed")) out.push(el.getAttribute("aria-pressed") === "true" ? "pressed" : "not pressed");
    if (el.hasAttribute("aria-expanded")) out.push(el.getAttribute("aria-expanded") === "true" ? "expanded" : "collapsed");
    if (tag === "summary") { const d = el.closest("details"); if (d) out.push(d.open ? "expanded" : "collapsed"); }
    if (el.getAttribute("aria-selected") === "true") out.push("selected");
    const cur = el.getAttribute("aria-current");
    if (cur && cur !== "false") out.push("current");
    if (el.getAttribute("aria-haspopup") && el.getAttribute("aria-haspopup") !== "false") out.push("has popup");
    if (r === "textbox" && (tag === "textarea" || el.getAttribute("aria-multiline") === "true")) out.push("multi line");
    return out;
  }
  function value(el, r) {
    const tag = el.tagName.toLowerCase();
    if (tag === "select") {
      const sel = Array.from(el.selectedOptions).map(o => clean(o.textContent));
      return sel.join(", ");
    }
    if (tag === "textarea") return clean(el.value);
    if (tag === "input") {
      const t = (el.getAttribute("type") || "text").toLowerCase();
      if (["checkbox", "radio", "button", "submit", "reset", "image", "file"].includes(t)) return "";
      if (t === "password") return el.value ? "filled" : "";
      return clean(el.value);
    }
    if (el.hasAttribute("aria-valuetext")) return el.getAttribute("aria-valuetext");
    if (el.hasAttribute("aria-valuenow")) return el.getAttribute("aria-valuenow");
    return "";
  }
  function describedBy(el) {
    const by = el.getAttribute("aria-describedby");
    if (!by) return "";
    return clean(by.split(/\s+/).map(id => { const t = document.getElementById(id); return t ? text(t) : ""; }).join(" "));
  }
  const elements = new Map(); // by reference; searching the page for each one is slow on large pages
  function ref(el) {
    if (!el.dataset.sraRef) { el.dataset.sraRef = "e" + next; next += 1; }
    elements.set(el.dataset.sraRef, el);
    return el.dataset.sraRef;
  }
  // The question a control belongs to: "Right to work: Yes" rather than just "Yes".
  function groupOf(el) {
    const g = el.closest("fieldset, [role=group], [role=radiogroup]");
    return g && g !== el ? name(g, "group") : "";
  }
  // Whether the page asks for changes here to be read out. The nearest mark wins.
  function liveOf(el) {
    for (let p = el; p; p = p.parentElement) {
      const set = p.getAttribute("aria-live");
      if (set) return set;
      const r = p.getAttribute("role") || (p.tagName === "OUTPUT" ? "status" : "");
      if (r === "alert") return "assertive";
      if (r === "status" || r === "log") return "polite";
      if (r === "timer" || r === "marquee") return "off";
    }
    return null;
  }
  const describing = new Set(Array.from(document.querySelectorAll("[aria-describedby]"))
    .flatMap(e => e.getAttribute("aria-describedby").split(/\s+/)));
  const NAMING_TAGS = new Set(["label", "legend", "caption", "figcaption", "option", "datalist"]);
  function ownText(el) {
    return clean(Array.from(el.childNodes).filter(c => c.nodeType === Node.TEXT_NODE)
      .map(c => c.nodeValue).join(" "));
  }
  function landmarkOf(el) {
    let p = el.parentElement;
    while (p) {
      const r = role(p);
      if (r && ["banner", "navigation", "main", "complementary", "contentinfo", "search", "form", "region", "dialog"].includes(r)) {
        const n = name(p, r);
        return n ? r + " " + n : r;
      }
      p = p.parentElement;
    }
    return "";
  }
  function formOf(el) {
    const f = el.form || el.closest("form");
    return f ? ref(f) : "";
  }

  function walk(el) {
    const tag = el.tagName.toLowerCase();
    if (SKIP_TAGS.has(tag) || isHidden(el)) return;
    if (["iframe", "canvas", "object", "embed"].includes(tag)) {
      nodes.push({ ref: ref(el), role: "unreadable", name: name(el, "unreadable"), tag: tag, states: [], level: null,
        landmark: landmarkOf(el), form: "", value: "", href: "", description: "",
        input_type: null, options: [], group: "", live: null });
      return;
    }
    const r = role(el);
    if (r && r !== "presentation" && r !== "none") {
      // A block that only wraps a single interactive child is announced via the child.
      const onlyChild = TEXT_ROLES.has(r) && el.children.length === 1 && clean(text(el)) === clean(text(el.children[0]))
        && role(el.children[0]) && !TEXT_ROLES.has(role(el.children[0]));
      const n = name(el, r);
      const emit = !onlyChild && (n || !(TEXT_ROLES.has(r) || r === "status" || r === "alert"));
      if (emit) {
        const node = {
          ref: ref(el), role: r === "form_unnamed" ? "form" : r, name: n, tag: tag,
          states: states(el, r), level: null, landmark: landmarkOf(el), form: "",
          value: value(el, r), href: "", description: describedBy(el), input_type: null, options: [], group: "",
          live: liveOf(el),
        };
        if (r === "heading") node.level = parseInt(el.getAttribute("aria-level") || tag.slice(1), 10) || 2;
        if (r === "link") node.href = el.getAttribute("href") || "";
        if (tag === "input") node.input_type = (el.getAttribute("type") || "text").toLowerCase();
        if (tag === "button") node.input_type = el.form ? el.type : "button";
        if (tag === "select") node.options = Array.from(el.options).map(o => clean(o.textContent));
        if (r === "list" && !n) node.name = el.children.length + " items";
        if (["input", "select", "textarea", "button"].includes(tag)) {
          node.form = formOf(el);
          node.group = groupOf(el);
        }
        if (TEXT_ROLES.has(r) && tag !== "li") {
          // Text blocks: emit the text but do not descend, unless they hold controls.
          node.form = "";
          nodes.push(node);
          if (!hasControls(el)) return;
          node.name = ownText(el);
          if (!node.name) nodes.pop();
        } else if (tag === "li") {
          const own = ownText(el);
          if (own) { node.name = own; nodes.push(node); }
        } else {
          nodes.push(node);
        }
      }
      if (["button", "a", "select", "textarea", "input", "img", "summary"].includes(tag) && !(tag === "a" && el.querySelector("input, button, select"))) return;
      if (["link", "button", "img"].includes(r)) return;
      // A heading may wrap the link or accordion button the user needs.
      if (["heading", "status", "alert"].includes(r) && !hasControls(el)) return;
      if (r === "heading") {
        for (const c of el.querySelectorAll("a[href], button")) walk(c);
        return;
      }
    } else if (!r && !NAMING_TAGS.has(tag) && !describing.has(el.id)) {
      // Loose text in a div, span, dt or dd is read out too.
      const whole = !hasControls(el) && !el.querySelector("h1, h2, h3, h4, h5, h6, p, li, div, td, dt, dd, label");
      const t = whole ? clean(text(el)) : ownText(el);
      if (t) {
        nodes.push({ ref: ref(el), role: "text", name: t, tag: tag, states: [], level: null,
          landmark: landmarkOf(el), form: "", value: "", href: "", description: "",
          input_type: null, options: [], group: "", live: liveOf(el) });
      }
      if (whole) return;
    }
    for (const child of el.children) walk(child);
  }

  // The words in an element that are not part of a control.
  function prose(el) {
    return Array.from(el.childNodes).map(c => {
      if (c.nodeType === Node.TEXT_NODE) return c.nodeValue;
      if (c.nodeType !== Node.ELEMENT_NODE || c.matches(CONTROLS) || clickable.has(c)) return "";
      return SKIP_TAGS.has(c.tagName.toLowerCase()) || isHidden(c) ? "" : prose(c) + " ";
    }).join("");
  }
  // Where a control is, in the page's own words: its table row, a heading or the text beside it.
  function placeOf(el) {
    for (let p = el.parentElement; p && p !== root; p = p.parentElement) {
      if (p.tagName === "TR" || p.getAttribute("role") === "row") {
        const cells = Array.from(p.children).filter(c => !c.contains(el) && clean(text(c)));
        const head = cells.find(c => c.tagName === "TH" || c.getAttribute("role") === "rowheader");
        const cell = head || cells[0];
        if (cell) return clean(text(cell));
      }
      const before = Array.from(p.querySelectorAll("h1, h2, h3, h4, h5, h6, [role=heading]"))
        .filter(h => !h.contains(el) && !isHidden(h) && (h.compareDocumentPosition(el) & Node.DOCUMENT_POSITION_FOLLOWING));
      if (before.length) return clean(text(before[before.length - 1]));
      const beside = clean(prose(p)).split(" ").slice(0, 8).join(" ");
      if (beside && p !== document.body) return beside;
    }
    return "";
  }

  function isControl(n) { return ["link", "button", "upload", "tab", "menuitem", "switch", "checkbox", "textbox",
    "searchbox", "combobox", "listbox", "spinbutton", "slider"].includes(n.role); }

  // Words that probably say what a control without a name is for.
  function words(s) { return clean((s || "").replace(/([a-z])([A-Z])/g, "$1 $2").replace(/[-_+]|%20/g, " ")); }
  function lastPart(path) {
    return words((path.split(/[?#]/)[0].split("/").filter(Boolean).pop() || "").replace(/\.\w+$/, ""));
  }
  function wordsBeside(el, first, second) {
    for (let p = el, up = 0; p && p !== document.body && up < 3; p = p.parentElement, up += 1) {
      for (const step of [first, second]) {
        for (let near = p[step]; near; near = near[step]) {
          const isElement = near.nodeType === Node.ELEMENT_NODE;
          if (isElement && (near.matches(CONTROLS) || hasControls(near))) break; // another control's words
          if (isElement && (SKIP_TAGS.has(near.tagName.toLowerCase()) || isHidden(near))) continue;
          const t = clean(isElement ? text(near) : near.nodeType === Node.TEXT_NODE ? near.nodeValue : "");
          if (t) return t.replace(/[\s:*]+$/, "").slice(0, 60);
        }
      }
    }
    return "";
  }
  function guess(el, r) {
    if (["checkbox", "radio", "switch"].includes(r)) return wordsBeside(el, "nextSibling", "previousSibling");
    if (!["link", "button", "tab", "menuitem"].includes(r)) {
      return wordsBeside(el, "previousSibling", "nextSibling") || words(el.getAttribute("name"));
    }
    const drawn = el.querySelector("svg title");
    if (drawn && clean(drawn.textContent)) return clean(drawn.textContent);
    for (const e of [el, ...el.querySelectorAll("*")]) {
      for (const c of Array.from(e.classList || [])) {
        const m = c.match(/^(?:icon|ico|fa|glyphicon|bi|mdi)-(.+)$/);
        if (m) return words(m[1]);
      }
      const src = e.getAttribute("src");
      if (src && !src.startsWith("data:")) return lastPart(src);
    }
    return lastPart(el.getAttribute("href") || "");
  }

  walk(document.body || root);
  if (repair) {
    for (const n of nodes) {
      if (n.name || !(isControl(n) || n.role === "radio")) continue;
      n.name = guess(elements.get(n.ref), n.role);
      n.guessed = !!n.name;
    }
  }
  const times = {};
  for (const n of nodes) if (isControl(n)) times[n.role + n.name] = (times[n.role + n.name] || 0) + 1;
  for (const n of nodes) {
    const repeated = isControl(n) && (!n.name || times[n.role + n.name] > 1);
    n.place = repeated ? placeOf(elements.get(n.ref)) : null;
  }
  root.dataset.sraNext = String(next);
  return { url: location.href, title: document.title, nodes: nodes };
}
