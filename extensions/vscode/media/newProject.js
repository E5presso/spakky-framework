// Draws the new-project page. What a project would hold, and whether it can be created, is
// decided by `spakky init --dry-run`, which the extension runs; nothing of that is computed here.
(function () {
  const vscode = acquireVsCodeApi();
  const root = document.getElementById("root");
  /** The page's words in the editor's display language, keyed by the English words. */
  const strings = JSON.parse(document.body.dataset.strings || "{}");
  const PLAN_DELAY_MS = 250;
  const INDENT_PX = 14;
  const FORM_ID = "new-project-form";
  const MANIFEST = "pyproject.toml";
  /** How many colours the style sheet has for the categories (`.tone-0` …); a later category starts over. */
  const TONES = 7;
  const TICK_MS = 500;

  function t(text, ...values) {
    return (strings[text] ?? text).replace(/\{(\d+)\}/g, (placeholder, index) =>
      Number(index) < values.length ? String(values[Number(index)]) : placeholder,
    );
  }

  function element(tag, className, text) {
    const node = document.createElement(tag);
    if (className) {
      node.className = className;
    }
    if (text !== undefined) {
      node.textContent = text;
    }
    return node;
  }

  function icon(name, title) {
    const node = element("i", `codicon codicon-${name}`);
    if (title) {
      node.title = title;
      node.setAttribute("role", "img");
      node.setAttribute("aria-label", title);
    } else {
      node.setAttribute("aria-hidden", "true");
    }
    return node;
  }

  function button(label, className, onClick, iconName) {
    const node = element("button", className);
    node.type = "button";
    if (iconName) {
      node.append(icon(iconName));
    }
    node.append(element("span", "", label));
    node.addEventListener("click", onClick);
    return node;
  }

  function send(message) {
    vscode.postMessage(message);
  }

  /** The class of a category's colour, or none for what has no category. */
  function tone(index) {
    return typeof index === "number" ? `tone-${index % TONES}` : "";
  }

  const state = {
    phase: "loading",
    model: { templates: [], groups: [] },
    directory: "",
    values: { name: "", package: "", template: "", plugins: [], python: "", docker: false },
    filter: "",
    /** `idle`: no name yet. `loading`, `ok` with `preview`, `error` with `message` and maybe `field`. */
    plan: { status: "idle" },
    /** The last preview that was drawn, to mark what a change of the form added to it. */
    drawn: undefined,
    /** The tab of the preview that is open, and the file the Files tab shows. */
    tab: "files",
    file: undefined,
    /** The plugin whose chip has the pointer or the focus. */
    pointed: undefined,
    turn: 0,
    timer: undefined,
    log: [],
    /** Name of the project being created, as the extension took it. */
    creating: "",
    /** When each step of creating began and ended, by its name. */
    steps: {},
    clock: undefined,
    result: undefined,
    failure: undefined,
    unavailable: undefined,
  };
  /** Parts of the form that are updated in place, so typing keeps its focus. */
  let form;

  function template() {
    return state.model.templates.find((candidate) => candidate.name === state.values.template);
  }

  function locked(name) {
    return (template()?.plugins ?? []).includes(name);
  }

  function selected(name) {
    return locked(name) || state.values.plugins.includes(name);
  }

  // ---------------------------------------------------------------------------
  // Asking the command what would be created
  // ---------------------------------------------------------------------------

  function requestPlan() {
    clearTimeout(state.timer);
    state.turn += 1;
    if (!state.values.name.trim()) {
      state.plan = { status: "idle" };
      updatePlan();
      return;
    }
    state.plan = { status: "loading", preview: state.plan.preview };
    updatePlan();
    const turn = state.turn;
    state.timer = setTimeout(() => send({ type: "plan", turn, values: state.values }), PLAN_DELAY_MS);
  }

  function changed() {
    vscode.setState({ values: state.values });
    requestPlan();
  }

  // ---------------------------------------------------------------------------
  // The parts every state of the page has: the head, the two columns, the bar
  // ---------------------------------------------------------------------------

  /** The Spakky mark and the name of the page. */
  function pageHead(title, ...below) {
    const header = element("header", "page-head");
    const mark = element("div", "brand");
    mark.setAttribute("aria-hidden", "true");
    mark.append(element("div", "brand-mark"));
    const text = element("div", "page-head-text");
    text.append(title, ...below);
    header.append(mark, text);
    return header;
  }

  /**
   * The page: the head, what is being worked on in the left column, what the project holds in
   * the right one, and a bar along the bottom that nothing scrolls under.
   */
  function shell(head, main, aside, bar) {
    const page = element("div", "shell");
    const body = element("div", "body");
    const columns = element("div", aside ? "columns" : "columns alone");
    columns.append(main);
    if (aside) {
      columns.append(aside);
    }
    body.append(head, columns);
    page.append(body);
    if (bar) {
      page.append(bar);
    }
    root.replaceChildren(page);
    return page;
  }

  /** The bar along the bottom: what it is about on the left, its buttons at the right end. */
  function actionBar(summary, ...buttons) {
    const bar = element("footer", "bar");
    const actions = element("div", "bar-actions");
    actions.append(...buttons);
    bar.append(summary, actions);
    return bar;
  }

  /** One fact of the bar's summary: an icon and a few words. */
  function barFact(iconName, words, className) {
    const fact = element("span", `bar-fact ${className ?? ""}`.trim());
    fact.append(icon(iconName), element("span", "", words));
    return fact;
  }

  /** `one` or `many`, already in the display language, with the count in place of `{0}`. */
  function counted(count, one, many) {
    return (count === 1 ? one : many).replace("{0}", String(count));
  }

  /** What the project is, in one line: its template, how much it holds, where it goes. */
  function summaryFacts(preview) {
    const choice = state.model.templates.find((candidate) => candidate.name === preview.template);
    const where = barFact("folder", preview.directory, "code path");
    where.title = preview.directory;
    return [
      barFact(choice?.icon ?? "symbol-class", preview.template, "code"),
      barFact("extensions", counted(preview.pluginCount, t("{0} plugin"), t("{0} plugins"))),
      barFact("files", counted(preview.fileCount, t("{0} file"), t("{0} files"))),
      where,
    ];
  }

  // ---------------------------------------------------------------------------
  // The form
  // ---------------------------------------------------------------------------

  function field(id, label, placeholder, key, className) {
    const wrap = element("div", `field ${className ?? ""}`.trim());
    const caption = element("label", "", label);
    caption.htmlFor = id;
    const input = element("input", "input");
    input.id = id;
    input.type = "text";
    input.spellcheck = false;
    input.autocomplete = "off";
    input.placeholder = placeholder;
    input.value = state.values[key];
    const hint = element("div", "hint");
    hint.id = `${id}-hint`;
    input.setAttribute("aria-describedby", hint.id);
    input.addEventListener("input", () => {
      state.values[key] = input.value;
      changed();
    });
    wrap.append(caption, input, hint);
    return { wrap, input, hint };
  }

  /** Moves the focus among `items` with the arrow keys, Home and End; one of them is in the tab order. */
  function roving(container, selector, onMove) {
    container.addEventListener("keydown", (event) => {
      const items = [...container.querySelectorAll(selector)].filter((item) => !item.hidden);
      const at = items.indexOf(document.activeElement);
      if (at < 0) {
        return;
      }
      let to = at;
      if (event.key === "ArrowRight" || event.key === "ArrowDown") {
        to = (at + 1) % items.length;
      } else if (event.key === "ArrowLeft" || event.key === "ArrowUp") {
        to = (at - 1 + items.length) % items.length;
      } else if (event.key === "Home") {
        to = 0;
      } else if (event.key === "End") {
        to = items.length - 1;
      } else {
        return;
      }
      event.preventDefault();
      for (const item of items) {
        item.tabIndex = -1;
      }
      items[to].tabIndex = 0;
      items[to].focus();
      onMove?.(items[to]);
    });
  }

  /** One class of the example code, as a box of the template's picture. */
  function diagramNode(name) {
    return element("span", "node code", `@${name}`);
  }

  /**
   * The picture of a template: what calls into the application, and the classes of its example
   * code from the outside in. A template of one class is drawn as that class inside the container.
   */
  function diagram(choice) {
    const picture = element("div", `diagram ${tone(choice.tone)}`.trim());
    picture.setAttribute("aria-hidden", "true");
    const entry = element("span", "entry");
    entry.append(icon(choice.icon));
    const [first, ...inner] = choice.steps;
    if (!first) {
      picture.append(entry);
      return picture;
    }
    if (inner.length === 0) {
      const container = element("div", "container");
      container.append(entry, diagramNode(first));
      picture.append(container);
      return picture;
    }
    const top = element("div", "diagram-row");
    top.append(entry, element("span", "wire"), diagramNode(first));
    top.lastChild.classList.add("outer");
    picture.append(top);
    for (const name of inner) {
      const row = element("div", "diagram-row inner");
      row.append(element("span", "elbow"));
      if (choice.eventDriven.includes(name)) {
        // An event goes this way, not a call: a dashed line with the mark of an event on it.
        row.classList.add("by-event");
        row.append(icon("zap"));
      }
      row.append(diagramNode(name));
      picture.append(row);
    }
    return picture;
  }

  function templateCard(choice) {
    const card = element("button", "card template");
    card.type = "button";
    card.setAttribute("role", "radio");
    card.dataset.name = choice.name;
    const mark = element("span", "mark");
    mark.append(icon("check"));
    const run = element("div", "template-run");
    run.append(icon("play"), element("span", "", choice.runSummary));
    const words = element("div", "template-words");
    const title = element("div", "template-title", choice.title);
    title.append(" ", element("span", "template-name code", choice.name));
    words.append(title, run);
    card.append(mark, diagram(choice), words);
    // The example sentence names what the picture draws; it is read out and shown on hover.
    card.title = choice.example;
    card.setAttribute("aria-label", `${choice.name}: ${choice.title}. ${choice.example} ${choice.runSummary}`);
    card.addEventListener("click", () => chooseTemplate(choice.name));
    return card;
  }

  function chooseTemplate(name) {
    if (state.values.template === name) {
      return;
    }
    state.values.template = name;
    // What the template brings is no longer the user's own choice.
    state.values.plugins = state.values.plugins.filter((plugin) => !locked(plugin));
    updateTemplates();
    updatePlugins();
    changed();
  }

  function chip(plugin, group) {
    const node = element("button", `chip ${tone(group.tone)}`);
    node.type = "button";
    node.dataset.name = plugin.name;
    node.dataset.search = `${plugin.name} ${plugin.package} ${plugin.description} ${plugin.needsService ?? ""} ${plugin.community ? "community" : ""}`.toLowerCase();
    node.setAttribute("aria-describedby", "plugin-detail");
    node.append(icon("check"), element("span", "code", plugin.name));
    node.firstChild.classList.add("mark");
    if (plugin.needsService) {
      node.append(icon("server"));
    }
    if (plugin.community) {
      node.append(icon("unverified"));
    }
    node.addEventListener("click", () => {
      if (locked(plugin.name)) {
        return;
      }
      state.values.plugins = selected(plugin.name)
        ? state.values.plugins.filter((name) => name !== plugin.name)
        : [...state.values.plugins, plugin.name];
      updatePlugins();
      changed();
    });
    const describe = () => {
      state.pointed = plugin;
      showPluginDetail();
    };
    node.addEventListener("focus", describe);
    node.addEventListener("mouseenter", describe);
    return node;
  }

  function allPlugins() {
    return state.model.groups.flatMap((group) => group.plugins);
  }

  function chosenPlugins() {
    return allPlugins().filter((item) => selected(item.name));
  }

  /** What is said of chosen plugins that were published outside the Spakky repository. */
  function communityNotice(names) {
    return t("Community plugins, not verified by the Spakky project: {0}", names.join(", "));
  }

  /** One fact of a plugin below its description: an icon and a few words. */
  function detailFact(iconName, ...parts) {
    const fact = element("span", "detail-fact");
    fact.append(icon(iconName), ...parts);
    return fact;
  }

  /** Says what the plugin under the pointer or the focus adds; without one, what the marks on the chips mean. */
  function showPluginDetail() {
    const plugin = state.pointed;
    form.detail.replaceChildren();
    form.detail.classList.toggle("empty", !plugin);
    if (!plugin) {
      // With a plugin that needs a server chosen, that is what there is to say; else how to read about one.
      const services = [...new Set(chosenPlugins().map((item) => item.needsService).filter(Boolean))];
      const unverified = chosenPlugins().filter((item) => item.community).map((item) => item.name);
      const how = element("span", services.length + unverified.length > 0 ? "detail-warning" : "");
      if (services.length > 0) {
        how.append(
          icon("warning"),
          element("span", "", t("The application connects to {0} when it starts, so it needs it running.", services.join(", "))),
        );
      }
      if (unverified.length > 0) {
        how.append(icon("unverified"), element("span", "", communityNotice(unverified)));
      }
      how.title = how.textContent;
      if (services.length + unverified.length === 0) {
        how.textContent = t("Point at a plugin, or move to it with the arrow keys, to read what it adds.");
      }
      const legend = element("span", "legend-line");
      for (const [name, words] of [
        ["check", t("Selected")],
        ["lock", t("Required by the template")],
        ["server", t("Needs a running server")],
        // Said only when the list has such a plugin.
        ...(allPlugins().some((item) => item.community) ? [["unverified", t("Community, not verified")]] : []),
      ]) {
        const entry = element("span", "legend-entry");
        entry.append(icon(name), words);
        legend.append(entry);
      }
      form.detail.append(how, legend);
      return;
    }
    const group = state.model.groups.find((candidate) => candidate.plugins.includes(plugin));
    const first = element("div", "detail-text");
    const name = element("span", `detail-name code ${tone(group?.tone)}`.trim());
    name.append(element("span", "dot"), plugin.name);
    first.append(name, element("span", "", plugin.description));
    const facts = element("div", "detail-facts");
    facts.append(detailFact("package", element("span", "code", plugin.package)));
    if (plugin.core.length > 0) {
      facts.append(detailFact("add", t("Comes with {0}", plugin.core.join(", "))));
    }
    if (plugin.needsService) {
      facts.append(detailFact("server", t("Needs a running {0}", plugin.needsService)));
    }
    if (locked(plugin.name)) {
      facts.append(detailFact("lock", t("Required by the {0} template", state.values.template)));
    }
    if (plugin.community) {
      facts.append(detailFact("unverified", t("Community plugin, not verified by the Spakky project")));
    }
    form.detail.append(first, facts);
  }

  /** The heading of one of the three steps of the form: its number, or a check once it is filled in. */
  function stepTitle(number, text, id) {
    const title = element("h2", "step");
    title.id = id;
    const mark = element("span", "step-number");
    mark.setAttribute("aria-hidden", "true");
    mark.append(element("span", "digit", String(number)), icon("check"));
    title.append(mark, element("span", "", text));
    return title;
  }

  function buildForm() {
    const header = pageHead(
      element("h1", "", t("New Spakky Project")),
      element("p", "muted", t("The preview shows what spakky init will write.")),
    );

    const main = element("form", "form");
    main.id = FORM_ID;
    main.setAttribute("aria-label", t("New Spakky Project"));
    main.addEventListener("submit", (event) => {
      event.preventDefault();
      create();
    });

    // 1. Basics: what the project is called and where it goes.
    const basics = element("section", "section");
    basics.setAttribute("aria-labelledby", "basics-title");
    const basicsTitle = stepTitle(1, t("Basics"), "basics-title");
    const names = element("div", "names");
    const name = field("name", t("Project name"), "shop", "name");
    const pack = field("package", t("Python package"), "", "package");
    pack.input.title = t("Folder under src/. Empty: the project name in snake_case.");
    const python = field("python", t("Python"), "", "python", "python");
    python.input.title = t("Python version");
    const location = element("div", "field location");
    const locationLabel = element("label", "", t("Location"));
    locationLabel.htmlFor = "location";
    const locationRow = element("div", "location-row");
    const path = element("input", "input code");
    path.id = "location";
    path.readOnly = true;
    const browse = element("button", "button secondary icon-only");
    browse.type = "button";
    browse.title = t("Browse…");
    browse.setAttribute("aria-label", t("Browse…"));
    browse.append(icon("folder-opened"));
    browse.addEventListener("click", () => send({ type: "browse" }));
    locationRow.append(path, browse);
    location.append(locationLabel, locationRow, element("div", "hint"));
    names.append(name.wrap, pack.wrap, python.wrap, location);
    basics.append(basicsTitle, names);

    // 2. Template
    const templates = element("section", "section");
    const templateTitle = stepTitle(2, t("Template"), "template-title");
    const cards = element("div", "templates");
    cards.setAttribute("role", "radiogroup");
    cards.setAttribute("aria-labelledby", templateTitle.id);
    cards.append(...state.model.templates.map(templateCard));
    roving(cards, ".template", (card) => chooseTemplate(card.dataset.name));
    templates.append(templateTitle, cards);

    // 3. Plugins and options
    const plugins = element("section", "section");
    plugins.setAttribute("aria-labelledby", "extras-title");
    const extrasTitle = stepTitle(3, t("Plugins and options"), "extras-title");
    const count = element("span", "count");
    extrasTitle.append(count);
    const search = element("input", "input search");
    search.type = "search";
    search.placeholder = t("Filter plugins");
    search.setAttribute("aria-label", t("Filter plugins"));
    search.value = state.filter;
    search.addEventListener("input", () => {
      state.filter = search.value;
      updatePlugins();
    });
    const pluginHead = element("div", "section-head");
    pluginHead.append(extrasTitle, search);
    const groups = element("div", "groups");
    groups.setAttribute("role", "group");
    groups.setAttribute("aria-labelledby", extrasTitle.id);
    for (const group of state.model.groups) {
      const row = element("div", "group");
      const title = element("div", `group-title ${tone(group.tone)}`);
      title.append(element("span", "dot"), group.title);
      const chips = element("div", "chips");
      chips.append(...group.plugins.map((plugin) => chip(plugin, group)));
      row.append(title, chips);
      groups.append(row);
    }
    roving(groups, ".chip");
    // The words stay on the chip that has the focus when the pointer leaves; without one they go.
    const forget = () => {
      const focused = document.activeElement?.closest?.(".chip");
      state.pointed = focused ? allPlugins().find((plugin) => plugin.name === focused.dataset.name) : undefined;
      showPluginDetail();
    };
    groups.addEventListener("mouseleave", forget);
    groups.addEventListener("focusout", () => setTimeout(forget));
    const none = element("p", "muted none", t("No plugin matches the filter."));
    const detail = element("div", "detail");
    detail.id = "plugin-detail";
    detail.setAttribute("aria-live", "polite");

    const docker = element("label", "check");
    const box = element("input");
    box.type = "checkbox";
    box.checked = state.values.docker;
    box.addEventListener("change", () => {
      state.values.docker = box.checked;
      changed();
    });
    docker.append(
      box,
      element("span", "label", t("Dockerfile")),
      element("span", "hint", t("Also write a Dockerfile and a .dockerignore for spakky image.")),
    );
    plugins.append(pluginHead, groups, none, detail, docker);

    main.append(basics, templates, plugins);

    const preview = element("aside", "preview");
    preview.setAttribute("aria-label", t("Preview"));

    const summary = element("div", "bar-summary");
    summary.setAttribute("aria-live", "polite");
    const status = element("span", "bar-status");
    status.setAttribute("role", "status");
    const submit = element("button", "button primary");
    submit.type = "submit";
    submit.setAttribute("form", FORM_ID);
    submit.append(icon("add"), element("span", "", t("Create Project")));
    shell(header, main, preview, actionBar(summary, status, submit));

    state.pointed = undefined;
    form = {
      name,
      pack,
      python,
      cards,
      groups,
      none,
      detail,
      count,
      path,
      submit,
      status,
      summary,
      preview,
      search,
      marks: [basicsTitle, templateTitle, extrasTitle],
    };
    updateTemplates();
    updatePlugins();
    updateDirectory();
    updatePlan();
    name.input.focus();
  }

  function updateTemplates() {
    for (const card of form.cards.querySelectorAll(".template")) {
      const here = card.dataset.name === state.values.template;
      card.classList.toggle("here", here);
      card.setAttribute("aria-checked", String(here));
      card.tabIndex = here ? 0 : -1;
    }
  }

  function updatePlugins() {
    const words = state.filter.toLowerCase().split(/\s+/).filter(Boolean);
    let shown = 0;
    let stop;
    for (const group of form.groups.querySelectorAll(".group")) {
      let any = false;
      for (const node of group.querySelectorAll(".chip")) {
        const name = node.dataset.name;
        const visible = words.every((word) => node.dataset.search.includes(word));
        node.hidden = !visible;
        any = any || visible;
        const on = selected(name);
        node.setAttribute("aria-pressed", String(on));
        node.classList.toggle("locked", locked(name));
        node.setAttribute("aria-disabled", String(locked(name)));
        node.querySelector(".mark").className = `mark codicon codicon-${locked(name) ? "lock" : "check"}`;
        node.tabIndex = -1;
        if (visible) {
          shown += 1;
          stop = stop ?? node;
        }
      }
      group.hidden = !any;
    }
    if (stop) {
      stop.tabIndex = 0;
    }
    form.none.hidden = shown > 0;
    const chosen = chosenPlugins();
    form.count.textContent = String(chosen.length);
    form.count.title = counted(chosen.length, t("{0} plugin selected"), t("{0} plugins selected"));
    form.count.setAttribute("aria-label", form.count.title);
    showPluginDetail();
  }

  function updateDirectory() {
    form.path.value = state.directory;
    form.path.title = state.directory;
  }

  function setHint(part, message, invalid) {
    part.hint.textContent = message;
    part.wrap.classList.toggle("invalid", invalid);
    part.input.setAttribute("aria-invalid", String(invalid));
  }

  // ---------------------------------------------------------------------------
  // The preview: files with their text, dependencies, pyproject.toml
  // ---------------------------------------------------------------------------

  /** `fresh` names what a list has that the list drawn before did not; nothing is fresh the first time. */
  function freshIn(before, now) {
    const known = new Set(before ?? now);
    return new Set(now.filter((item) => !known.has(item)));
  }

  const PYTHON_WORDS = new Set(
    "and as assert async await break class continue def del elif else except finally for from global if import in is lambda nonlocal not or pass raise return try while with yield None True False".split(" "),
  );
  const PYTHON_TOKEN = /(#.*$)|("""|''')|("(?:[^"\\\n]|\\.)*"|'(?:[^'\\\n]|\\.)*')|(@[A-Za-z_][\w.]*)|\b([A-Za-z_]\w*)\b|\b(\d+(?:\.\d+)?)\b/g;
  const TOML_TOKEN = /(#.*$)|("(?:[^"\\\n]|\\.)*"|'[^'\n]*')|\b(true|false)\b|\b(\d+(?:\.\d+)?)\b/g;

  function span(className, text) {
    return element("span", className, text);
  }

  /** The parts of one line of Python; `inside` is the quote of a string that began on a line above. */
  function pythonLine(line, inside) {
    const parts = [];
    let at = 0;
    if (inside) {
      const end = line.indexOf(inside);
      if (end < 0) {
        return { parts: [span("tok-string", line)], inside };
      }
      at = end + inside.length;
      parts.push(span("tok-string", line.slice(0, at)));
    }
    PYTHON_TOKEN.lastIndex = at;
    let match;
    while ((match = PYTHON_TOKEN.exec(line))) {
      if (match.index > at) {
        parts.push(line.slice(at, match.index));
      }
      at = match.index + match[0].length;
      if (match[1]) {
        parts.push(span("tok-comment", match[0]));
      } else if (match[2]) {
        const end = line.indexOf(match[2], at);
        if (end < 0) {
          parts.push(span("tok-string", line.slice(match.index)));
          return { parts, inside: match[2] };
        }
        at = end + match[2].length;
        parts.push(span("tok-string", line.slice(match.index, at)));
        PYTHON_TOKEN.lastIndex = at;
      } else if (match[3]) {
        parts.push(span("tok-string", match[0]));
      } else if (match[4]) {
        parts.push(span("tok-decorator", match[0]));
      } else if (match[5]) {
        parts.push(PYTHON_WORDS.has(match[0]) ? span("tok-keyword", match[0]) : match[0]);
      } else {
        parts.push(span("tok-number", match[0]));
      }
    }
    if (at < line.length) {
      parts.push(line.slice(at));
    }
    return { parts, inside: undefined };
  }

  function tomlLine(line) {
    if (/^\s*\[.*\]\s*(#.*)?$/.test(line)) {
      const end = line.lastIndexOf("]") + 1;
      return [span("tok-keyword", line.slice(0, end)), span("tok-comment", line.slice(end))];
    }
    const parts = [];
    let at = 0;
    const key = /^(\s*)([\w.-]+)(\s*=)/.exec(line);
    if (key) {
      parts.push(key[1], span("tok-name", key[2]), key[3]);
      at = key[0].length;
    }
    TOML_TOKEN.lastIndex = at;
    let match;
    while ((match = TOML_TOKEN.exec(line))) {
      if (match.index > at) {
        parts.push(line.slice(at, match.index));
      }
      at = match.index + match[0].length;
      parts.push(span(match[1] ? "tok-comment" : match[2] ? "tok-string" : match[3] ? "tok-keyword" : "tok-number", match[0]));
    }
    if (at < line.length) {
      parts.push(line.slice(at));
    }
    return parts;
  }

  /** A line of any other file: a comment when it starts with `#`, a heading in Markdown. */
  function plainLine(line, markdown) {
    if (/^\s*#/.test(line)) {
      return [span(markdown ? "tok-keyword" : "tok-comment", line)];
    }
    return [line];
  }

  /**
   * The text of a file with line numbers. Comments, strings, decorators and keywords are tinted
   * with the theme's own colours; this is not a parser, only enough to read a short file by.
   */
  function codeView(path, text) {
    const view = element("div", "code-view");
    view.tabIndex = 0;
    view.setAttribute("role", "region");
    view.setAttribute("aria-label", path);
    const lines = text.replace(/\n$/, "").split("\n");
    const python = path.endsWith(".py");
    const toml = path.endsWith(".toml");
    const markdown = path.endsWith(".md");
    let inside;
    lines.forEach((line, index) => {
      const row = element("div", "line");
      const code = element("span", "line-text");
      if (python) {
        const read = pythonLine(line, inside);
        inside = read.inside;
        code.append(...read.parts);
      } else {
        code.append(...(toml ? tomlLine(line) : plainLine(line, markdown)));
      }
      row.append(element("span", "line-number", String(index + 1)), code);
      view.append(row);
    });
    return view;
  }

  function fileTree(preview, before, onPick) {
    const list = element("ul", "tree");
    list.setAttribute("role", "listbox");
    list.setAttribute("aria-label", t("Files"));
    const fresh = freshIn(before?.files.map((row) => row.path), preview.files.map((row) => row.path));
    for (const row of preview.files) {
      const readable = !row.folder && row.path in preview.contents;
      const item = element("li", row.folder ? "folder" : "file");
      item.classList.toggle("fresh", fresh.has(row.path));
      const line = element(readable ? "button" : "div", "tree-row");
      line.style.paddingLeft = `${row.depth * INDENT_PX + 6}px`;
      line.append(icon(row.folder ? "folder" : "file"), element("span", "code", row.name));
      if (readable) {
        line.type = "button";
        line.dataset.path = row.path;
        line.setAttribute("role", "option");
        line.addEventListener("click", () => onPick(row.path));
      }
      item.append(line);
      list.append(item);
    }
    roving(list, "button.tree-row", (line) => onPick(line.dataset.path, true));
    return list;
  }

  function markerNote(preview) {
    return element(
      "p",
      "muted markers code",
      preview.markerCount === 1 ? t("+ {0} __init__.py", preview.markerCount) : t("+ {0} __init__.py files", preview.markerCount),
    );
  }

  /** The Files tab: the tree, and next to it the text of the file that is picked. */
  function filesPanel(preview, before) {
    const panel = element("div", "files");
    const side = element("div", "files-tree");
    const viewer = element("div", "viewer");
    const known = Object.keys(preview.contents).length > 0;
    panel.classList.toggle("tree-only", !known);
    const show = (path, keepFocus) => {
      state.file = path;
      for (const line of side.querySelectorAll("button.tree-row")) {
        const here = line.dataset.path === path;
        line.classList.toggle("here", here);
        line.setAttribute("aria-selected", String(here));
        line.tabIndex = here ? 0 : -1;
      }
      const head = element("div", "viewer-head code", path);
      viewer.replaceChildren(head, codeView(path, preview.contents[path]));
      if (!keepFocus) {
        return;
      }
      side.querySelector("button.tree-row.here")?.focus();
    };
    side.append(fileTree(preview, before, show));
    if (preview.markerCount > 0) {
      side.append(markerNote(preview));
    }
    panel.append(side);
    if (known) {
      panel.append(viewer);
      const picked = state.file !== undefined && state.file in preview.contents ? state.file : preview.entry;
      if (picked) {
        show(picked);
      }
    }
    return panel;
  }

  function dependencyList(title, packages, before) {
    const fresh = freshIn(before?.map((item) => item.name), packages.map((item) => item.name));
    const section = element("section", "dependency-group");
    const heading = element("h3", "subhead", title);
    heading.append(element("span", "count", String(packages.length)));
    const items = element("ul", "packages");
    for (const dependency of packages) {
      const item = element("li", `package code ${tone(dependency.tone)}`.trim());
      item.classList.toggle("fresh", fresh.has(dependency.name));
      item.append(element("span", "dot"), dependency.name);
      items.append(item);
    }
    section.append(heading, items);
    return section;
  }

  /** The Dependencies tab: what runs the application, what develops it, and what the colours mean. */
  function dependenciesPanel(preview, before) {
    const panel = element("div", "dependencies");
    panel.append(
      dependencyList(t("Runtime dependencies"), preview.dependencies, before?.dependencies),
      dependencyList(t("Development dependencies"), preview.devDependencies, before?.devDependencies),
    );
    const used = new Set(preview.dependencies.map((item) => item.tone).filter((index) => typeof index === "number"));
    const legend = element("div", "legend-line");
    for (const group of state.model.groups.filter((candidate) => used.has(candidate.tone))) {
      const entry = element("span", `legend-entry ${tone(group.tone)}`);
      entry.append(element("span", "dot"), group.title);
      legend.append(entry);
    }
    const others = element("span", "legend-entry");
    others.append(element("span", "dot"), t("Core packages and tools"));
    legend.append(others);
    panel.append(legend);
    return panel;
  }

  /** The pyproject.toml tab: the file as it will be written. */
  function manifestPanel(preview) {
    const panel = element("div", "manifest");
    panel.append(
      element("p", "muted manifest-note", t("uv writes the version of each dependency when the project is created.")),
      codeView(MANIFEST, preview.contents[MANIFEST]),
    );
    return panel;
  }

  /** What a project holds: where it goes, then its files, dependencies and pyproject.toml on tabs. */
  function previewBody(preview, before) {
    const body = element("div", "preview-body");
    const facts = element("dl", "facts");
    const fact = (label, value, old, className) => {
      const shown = element("dd", "code", value);
      shown.title = value;
      shown.classList.toggle("fresh", old !== undefined && old !== value);
      const pair = element("div", `fact ${className ?? ""}`.trim());
      pair.append(element("dt", "", label), shown);
      facts.append(pair);
    };
    fact(t("Folder"), preview.directory, before?.directory, "wide");
    fact(t("Package"), preview.package, before?.package);
    fact("Python", preview.python, before?.python);
    fact(t("Starts"), preview.run, before?.run, "wide");

    const tabs = [
      { id: "files", label: t("Files"), count: preview.fileCount, build: () => filesPanel(preview, before) },
      {
        id: "dependencies",
        // Not "Dependencies": the Pods view has that word for the pods a pod receives.
        label: t("Packages"),
        count: preview.dependencies.length + preview.devDependencies.length,
        build: () => dependenciesPanel(preview, before),
      },
    ];
    if (MANIFEST in preview.contents) {
      tabs.push({ id: "manifest", label: MANIFEST, code: true, build: () => manifestPanel(preview) });
    }
    if (!tabs.some((tab) => tab.id === state.tab)) {
      state.tab = tabs[0].id;
    }
    const list = element("div", "tabs");
    list.setAttribute("role", "tablist");
    const panel = element("div", "tab-panel");
    panel.setAttribute("role", "tabpanel");
    const open = (id) => {
      state.tab = id;
      for (const node of list.querySelectorAll(".tab")) {
        const here = node.dataset.tab === id;
        node.classList.toggle("here", here);
        node.setAttribute("aria-selected", String(here));
        node.tabIndex = here ? 0 : -1;
      }
      panel.replaceChildren(tabs.find((tab) => tab.id === id).build());
    };
    for (const tab of tabs) {
      const node = element("button", "tab");
      node.type = "button";
      node.dataset.tab = tab.id;
      node.setAttribute("role", "tab");
      node.append(element("span", tab.code ? "code" : "", tab.label));
      if (tab.count !== undefined) {
        node.append(element("span", "count", String(tab.count)));
      }
      node.addEventListener("click", () => open(tab.id));
      list.append(node);
    }
    roving(list, ".tab", (node) => open(node.dataset.tab));
    open(state.tab);
    body.append(facts, list, panel);
    return body;
  }

  function previewTitle(busy) {
    const title = element("h2", "preview-title", t("Preview"));
    if (busy) {
      title.append(icon("loading codicon-modifier-spin", t("Checking…")));
    }
    return title;
  }

  function updatePlan() {
    if (!form) {
      return;
    }
    const plan = state.plan;
    const field = plan.status === "error" ? plan.field : undefined;
    setHint(form.name, field === "name" ? plan.message : "", field === "name");
    setHint(form.pack, field === "package" ? plan.message : "", field === "package");
    setHint(form.python, field === "python" ? plan.message : "", field === "python");
    form.pack.input.placeholder = plan.preview && !state.values.package ? plan.preview.package : "";
    form.python.input.placeholder = plan.preview?.python ?? "";
    form.submit.disabled = plan.status !== "ok";

    // A step is done when nothing of it stands in the way: its number becomes a check.
    const named = state.values.name.trim() !== "" && !["name", "package", "python"].includes(field);
    const done = [named, template() !== undefined, plan.status === "ok"];
    form.marks.forEach((mark, index) => mark.classList.toggle("done", done[index]));

    form.status.className = `bar-status ${plan.status}`;
    form.status.title = "";
    if (plan.status === "loading") {
      form.status.replaceChildren(icon("loading codicon-modifier-spin"), t("Checking…"));
    } else if (plan.status === "idle") {
      form.status.replaceChildren(t("Enter a project name first."));
    } else if (plan.status === "error") {
      form.status.replaceChildren(icon("error"), element("span", "", plan.message));
      form.status.title = plan.message;
    } else {
      form.status.replaceChildren();
    }
    const shown = plan.status === "ok" || plan.status === "loading" ? plan.preview : undefined;
    form.summary.replaceChildren(...(shown ? summaryFacts(shown) : []));

    const parts = [previewTitle(plan.status === "loading")];
    if (plan.status === "idle") {
      const empty = element("div", "state");
      empty.append(
        icon("files"),
        element("p", "state-title", t("Nothing to preview yet")),
        element("p", "muted", t("Enter a project name. The files and dependencies of the project are listed here before anything is written.")),
      );
      parts.push(empty);
    } else if (plan.status === "error") {
      const notice = element("div", "notice error");
      notice.setAttribute("role", "alert");
      const text = element("div");
      text.append(element("div", "state-title", t("This project cannot be created")), element("div", "", plan.message));
      notice.append(icon("error"), text);
      parts.push(notice);
    } else if (plan.preview) {
      // Only an answer of the command marks what is new; the wait before it shows the last one as it was.
      const body = previewBody(plan.preview, plan.status === "ok" ? state.drawn : plan.preview);
      body.classList.toggle("stale", plan.status === "loading");
      parts.push(body);
      if (plan.status === "ok") {
        state.drawn = plan.preview;
      }
    }
    form.preview.replaceChildren(...parts);
  }

  function create() {
    if (state.plan.status !== "ok") {
      return;
    }
    clearTimeout(state.timer);
    send({ type: "create", values: state.values });
  }

  // ---------------------------------------------------------------------------
  // Creating, created, failed
  // ---------------------------------------------------------------------------

  /** What `spakky init` does, in order. `uv` says when each of its runs is through. */
  const STEPS = ["files", "dependencies", "development", "format"];
  /** The line `uv add` ends a run with. */
  const INSTALLED = /^(Installed|Audited) \d+ packages? /;

  function beginSteps() {
    state.steps = { files: { from: Date.now() } };
  }

  function currentStep() {
    return STEPS.find((name) => state.steps[name] && state.steps[name].to === undefined);
  }

  /** Ends the step that is running and begins the one after it. */
  function advance() {
    const now = Date.now();
    const at = STEPS.indexOf(currentStep());
    if (at < 0) {
      return;
    }
    state.steps[STEPS[at]].to = now;
    if (at + 1 < STEPS.length) {
      state.steps[STEPS[at + 1]] = { from: now };
    }
  }

  /** Reads from a line of `uv` how far the command is. */
  function follow(line) {
    // The files are written before `uv` says anything.
    if (currentStep() === "files") {
      advance();
    }
    if (INSTALLED.test(line.trim()) && currentStep() !== "format") {
      advance();
    }
  }

  function seconds(ms) {
    return t("{0} s", (ms / 1000).toFixed(1));
  }

  /**
   * The steps of creating a project as a list: done, running, or not begun. `outcome` is
   * `running`, `done` (every step is done, whatever `uv` said) or `failed` (the running step failed).
   */
  function stepList(outcome, preview) {
    const counts = preview
      ? {
          files: counted(preview.fileCount, t("{0} file"), t("{0} files")),
          dependencies: counted(preview.dependencies.length, t("{0} package"), t("{0} packages")),
          development: counted(preview.devDependencies.length, t("{0} package"), t("{0} packages")),
        }
      : {};
    const labels = {
      files: t("Write the files"),
      dependencies: t("Install the dependencies"),
      development: t("Install the development dependencies"),
      format: t("Sort the imports and format the code with ruff"),
    };
    const list = element("ol", "steps");
    const running = currentStep();
    for (const name of STEPS) {
      const times = state.steps[name];
      let status = "waiting";
      if (outcome === "done" || times?.to !== undefined) {
        status = "done";
      } else if (name === running) {
        status = outcome === "failed" ? "failed" : "running";
      }
      const item = element("li", `step-row ${status}`);
      const mark = {
        done: () => icon("pass-filled", t("Done")),
        running: () => icon("loading codicon-modifier-spin", t("Running")),
        failed: () => icon("error", t("Failed")),
        waiting: () => icon("circle-large-outline", t("Not started")),
      }[status]();
      const text = element("span", "step-text", labels[name]);
      const note = element("span", "step-note muted");
      const parts = [];
      if (counts[name] && status !== "waiting") {
        parts.push(counts[name]);
      }
      if (times?.to !== undefined) {
        parts.push(seconds(times.to - times.from));
      } else if (status === "running" && times) {
        parts.push(seconds(Date.now() - times.from));
      }
      note.textContent = parts.join(" · ");
      item.append(mark, text, note);
      list.append(item);
    }
    return list;
  }

  function logBox() {
    const box = element("pre", "log code");
    box.setAttribute("role", "log");
    box.setAttribute("aria-label", t("Output of spakky init and uv"));
    box.tabIndex = 0;
    box.textContent = state.log.join("\n");
    return box;
  }

  function output(open) {
    const details = element("details", "output");
    details.open = open;
    details.append(element("summary", "", t("Output of spakky init and uv")), logBox());
    return details;
  }

  /** The preview of a page without the form: what the project holds, as the form showed it last. */
  function previewAside(preview) {
    if (!preview) {
      return undefined;
    }
    const aside = element("aside", "preview");
    aside.setAttribute("aria-label", t("Preview"));
    aside.append(previewTitle(false), previewBody(preview));
    return aside;
  }

  function stageHead(iconName, iconClass, title) {
    const head = element("h1", "stage-title");
    const mark = icon(iconName);
    mark.classList.add(...iconClass.split(" ").filter(Boolean));
    head.append(mark, element("span", "", title));
    return pageHead(head);
  }

  function stageMain(...parts) {
    const main = element("div", "form stage");
    main.append(...parts);
    return main;
  }

  function barSummary(preview) {
    const summary = element("div", "bar-summary");
    summary.append(...(preview ? summaryFacts(preview) : []));
    return summary;
  }

  function renderCreating() {
    clearInterval(state.clock);
    const progress = element("section", "progress");
    progress.setAttribute("aria-live", "polite");
    const draw = () => progress.replaceChildren(element("h2", "", t("Progress")), stepList("running", state.drawn));
    draw();
    state.redraw = draw;
    state.clock = setInterval(draw, TICK_MS);
    const cancel = button(t("Cancel"), "button secondary", () => send({ type: "cancel" }), "close");
    const page = shell(
      stageHead("loading", "codicon-modifier-spin", t("Creating {0}…", state.creating)),
      stageMain(
        element("p", "muted", t("spakky init writes the files, then uv resolves and installs the dependencies. This can take a minute the first time.")),
        progress,
        output(true),
      ),
      previewAside(state.drawn),
      actionBar(barSummary(state.drawn), cancel),
    );
    page.setAttribute("aria-busy", "true");
    cancel.focus();
  }

  /** One thing to do with a created project: what it is, and the button that does it. */
  function nextCard(iconName, title, text, label, step) {
    const card = element("div", "tile");
    const head = element("div", "tile-head");
    head.append(icon(iconName), element("span", "", title));
    card.append(head, element("p", "tile-text", text), button(label, "button secondary", () => send({ type: "next", step })));
    return card;
  }

  function renderCreated() {
    const report = state.result;
    // The text of the files is what the form showed last; the command that wrote them does not print it.
    const preview = state.drawn && state.drawn.directory === report.preview.directory ? state.drawn : report.preview;
    const progress = element("section", "progress");
    const ended = Math.max(0, ...STEPS.map((name) => state.steps[name]?.to ?? 0));
    const took = state.steps.files && ended ? seconds(ended - state.steps.files.from) : "";
    const title = element("h2", "", t("What was done"));
    if (took) {
      title.append(element("span", "count", took));
    }
    progress.append(title, stepList("done", report.preview));
    const nextTitle = element("h2", "", t("Next steps"));
    const nextHint = element("p", "muted next-hint", t("Each of these opens the project in this window first."));
    const next = element("div", "tiles");
    next.append(
      nextCard("play", t("Run it"), t("spakky run starts {0}.", report.target), t("Run Application"), "run"),
      nextCard("add", t("Add a class"), t("A use case, an entity, a controller, and more kinds."), t("New..."), "generate"),
      nextCard("extensions", t("Add plugins"), t("A database, messaging, security, tracing."), t("Open Plugins"), "plugins"),
    );
    const open = button(t("Open in New Window"), "button primary", () => send({ type: "open", how: "new" }), "empty-window");
    const parts = [progress, nextTitle, nextHint, next, output(false)];
    const unverified = chosenPlugins().filter((item) => item.community).map((item) => item.name);
    if (unverified.length > 0) {
      const notice = element("div", "notice warning");
      notice.append(icon("unverified"), element("span", "", communityNotice(unverified)));
      parts.splice(1, 0, notice);
    }
    shell(
      stageHead("pass-filled", "passed", t("{0} is ready", report.project)),
      stageMain(...parts),
      previewAside(preview),
      actionBar(
        barSummary(report.preview),
        button(t("Add to Workspace"), "button secondary", () => send({ type: "open", how: "add" }), "new-folder"),
        button(t("Open in This Window"), "button secondary", () => send({ type: "open", how: "current" }), "folder-opened"),
        open,
      ),
    );
    open.focus();
  }

  function renderFailed() {
    const cancelled = state.failure.cancelled;
    const notice = element("div", cancelled ? "notice" : "notice error");
    notice.setAttribute("role", "alert");
    notice.append(
      icon(cancelled ? "circle-slash" : "error"),
      element(
        "span",
        "",
        cancelled ? t("The command was stopped. Files it had already written may remain in the project folder.") : state.failure.message,
      ),
    );
    const progress = element("section", "progress");
    progress.append(element("h2", "", t("Progress")), stepList("failed", state.drawn));
    const back = button(
      t("Back to the Form"),
      "button primary",
      () => {
        state.phase = "form";
        render();
        requestPlan();
      },
      "arrow-left",
    );
    shell(
      stageHead(
        cancelled ? "circle-slash" : "error",
        cancelled ? "" : "failed",
        cancelled ? t("Creating {0} was cancelled", state.creating) : t("Could not create {0}", state.creating),
      ),
      stageMain(notice, progress, output(true)),
      previewAside(state.drawn),
      actionBar(barSummary(state.drawn), button(t("Show Output"), "button secondary", () => send({ type: "output" })), back),
    );
    back.focus();
  }

  // ---------------------------------------------------------------------------
  // The states before the form
  // ---------------------------------------------------------------------------

  function actions(...buttons) {
    const row = element("div", "actions");
    row.append(...buttons);
    return row;
  }

  /** The page with its title and one part below it. */
  function plainPage(part) {
    const main = element("div", "form");
    main.append(part);
    shell(pageHead(element("h1", "", t("New Spakky Project"))), main);
  }

  function renderLoading() {
    const wait = element("p", "muted");
    wait.append(icon("loading codicon-modifier-spin"), ` ${t("Reading the templates and plugins from spakky catalog…")}`);
    plainPage(wait);
  }

  function renderUnavailable() {
    const missing = state.unavailable.reason === "missing";
    const box = element("div", "state");
    box.append(
      element("p", "state-title", missing ? t("The spakky executable was not found") : t("spakky catalog failed")),
      element(
        "p",
        missing ? "muted" : "code",
        missing
          ? t("The templates and plugins of this form come from the spakky executable. Set spakky.languageServer.command to its path, or install spakky-cli.")
          : state.unavailable.message,
      ),
      actions(
        button(t("Try Again"), "button", () => {
          state.phase = "loading";
          render();
          send({ type: "ready" });
        }, "refresh"),
        button(t("Open Settings"), "button secondary", () => send({ type: "settings" })),
        button(t("Show Output"), "button secondary", () => send({ type: "output" })),
      ),
    );
    plainPage(box);
  }

  function render() {
    form = undefined;
    clearInterval(state.clock);
    state.redraw = undefined;
    switch (state.phase) {
      case "loading":
        return renderLoading();
      case "unavailable":
        return renderUnavailable();
      case "form":
        return buildForm();
      case "creating":
        return renderCreating();
      case "created":
        return renderCreated();
      case "failed":
        return renderFailed();
    }
  }

  // ---------------------------------------------------------------------------
  // Messages of the extension
  // ---------------------------------------------------------------------------

  window.addEventListener("message", (event) => {
    const message = event.data;
    switch (message.type) {
      case "catalog": {
        state.model = message.model;
        state.directory = message.directory;
        const kept = vscode.getState()?.values;
        if (kept) {
          Object.assign(state.values, kept);
        }
        const names = state.model.templates.map((choice) => choice.name);
        if (!names.includes(state.values.template)) {
          state.values.template = names[0] ?? "";
        }
        state.phase = "form";
        render();
        requestPlan();
        break;
      }
      case "unavailable":
        state.unavailable = { reason: message.reason, message: message.message };
        state.phase = "unavailable";
        render();
        break;
      case "fill":
        // The extension's own tests and pictures set the form this way.
        Object.assign(state.values, message.values);
        state.filter = message.filter ?? state.filter;
        state.tab = message.tab ?? state.tab;
        state.file = message.file ?? state.file;
        if (state.phase === "form") {
          render();
          const pointed = allPlugins().find((plugin) => plugin.name === message.point);
          if (pointed) {
            state.pointed = pointed;
            const chipOf = form.groups.querySelector(`.chip[data-name="${CSS.escape(pointed.name)}"]`);
            chipOf?.classList.add("pointed");
            showPluginDetail();
          }
          requestPlan();
        }
        break;
      case "directory":
        state.directory = message.directory;
        if (form) {
          updateDirectory();
          requestPlan();
        }
        break;
      case "plan":
        if (message.turn === state.turn) {
          state.plan = { status: "ok", preview: message.preview };
          updatePlan();
        }
        break;
      case "planError":
        if (message.turn === state.turn) {
          state.plan = { status: "error", message: message.message, field: message.field };
          updatePlan();
        }
        break;
      case "progress": {
        state.log.push(message.line);
        follow(message.line);
        state.redraw?.();
        const box = root.querySelector(".log");
        if (box) {
          box.textContent = state.log.join("\n");
          box.scrollTop = box.scrollHeight;
        }
        break;
      }
      case "creating":
        clearTimeout(state.timer);
        state.creating = message.name;
        state.log = [];
        beginSteps();
        state.phase = "creating";
        render();
        break;
      case "created": {
        // Whatever `uv` said, the command is through: the step that was running ended now.
        const last = currentStep();
        if (last) {
          state.steps[last].to = Date.now();
        }
        state.result = message.result;
        state.phase = "created";
        vscode.setState(undefined);
        render();
        break;
      }
      case "failed":
        state.failure = { message: message.message, cancelled: message.cancelled === true };
        state.phase = "failed";
        render();
        break;
    }
  });

  render();
  send({ type: "ready" });
})();
