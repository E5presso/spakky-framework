// Draws the new-project page. What a project would hold, and whether it can be created, is
// decided by `spakky init --dry-run`, which the extension runs; nothing of that is computed here.
(function () {
  const vscode = acquireVsCodeApi();
  const root = document.getElementById("root");
  /** The page's words in the editor's display language, keyed by the English words. */
  const strings = JSON.parse(document.body.dataset.strings || "{}");
  const PLAN_DELAY_MS = 250;
  const INDENT_PX = 16;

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

  const state = {
    phase: "loading",
    model: { templates: [], groups: [] },
    directory: "",
    values: { name: "", package: "", template: "", plugins: [], python: "", docker: false },
    filter: "",
    /** `idle`: no name yet. `loading`, `ok` with `preview`, `error` with `message` and maybe `field`. */
    plan: { status: "idle" },
    turn: 0,
    timer: undefined,
    log: [],
    /** Name of the project being created, as the extension took it. */
    creating: "",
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

  function templateCard(choice) {
    const card = element("button", "card template");
    card.type = "button";
    card.setAttribute("role", "radio");
    card.dataset.name = choice.name;
    const head = element("div", "card-head");
    head.append(icon(choice.icon), element("span", "card-name", choice.name), icon("check"));
    head.lastChild.classList.add("mark");
    const badge = element("div", "badge code", `${choice.runProgram} · ${choice.runKind}`);
    badge.title = t("Started by spakky run as: {0}", choice.runProgram);
    card.append(head, element("div", "template-text", choice.description), badge);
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

  function chip(plugin) {
    const node = element("button", "chip");
    node.type = "button";
    node.dataset.name = plugin.name;
    node.dataset.search = `${plugin.name} ${plugin.description} ${plugin.needsService ?? ""}`.toLowerCase();
    node.append(icon("check"), element("span", "code", plugin.name));
    node.firstChild.classList.add("mark");
    if (plugin.needsService) {
      node.append(icon("server"));
    }
    node.title = plugin.description;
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
    const describe = () => showPluginDetail(plugin);
    node.addEventListener("focus", describe);
    node.addEventListener("mouseenter", describe);
    return node;
  }

  function showPluginDetail(plugin) {
    form.detail.replaceChildren();
    if (!plugin) {
      const count = state.model.groups.flatMap((group) => group.plugins).filter((item) => selected(item.name)).length;
      form.detail.append(
        count === 1 ? t("{0} plugin selected.", count) : t("{0} plugins selected.", count),
        " ",
        t("Point at a plugin to read what it adds."),
      );
      return;
    }
    form.detail.append(element("span", "code detail-name", plugin.name), ` — ${plugin.description}`);
    if (locked(plugin.name)) {
      form.detail.append(" ", t("Comes with the {0} template.", state.values.template));
    }
  }

  function buildForm() {
    const page = element("div", "page");
    const header = element("header", "page-head");
    header.append(
      element("h1", "", t("New Spakky Project")),
      element("p", "muted", t("Choose a template and plugins. The preview shows what spakky init will write.")),
    );

    const layout = element("div", "layout");
    const main = element("form", "form");
    main.setAttribute("aria-label", t("New Spakky Project"));
    main.addEventListener("submit", (event) => {
      event.preventDefault();
      create();
    });

    // Name
    const names = element("section", "section names");
    const name = field("name", t("Project name"), "shop", "name");
    const pack = field("package", t("Python package"), "", "package");
    names.append(name.wrap, pack.wrap);

    // Template
    const templates = element("section", "section");
    const templateTitle = element("h2", "", t("Template"));
    templateTitle.id = "template-title";
    const cards = element("div", "templates");
    cards.setAttribute("role", "radiogroup");
    cards.setAttribute("aria-labelledby", templateTitle.id);
    cards.append(...state.model.templates.map(templateCard));
    roving(cards, ".template", (card) => chooseTemplate(card.dataset.name));
    templates.append(templateTitle, cards);

    // Plugins
    const plugins = element("section", "section");
    const pluginHead = element("div", "section-head");
    const pluginTitle = element("h2", "", t("Plugins"));
    pluginTitle.id = "plugin-title";
    const search = element("input", "input search");
    search.type = "search";
    search.placeholder = t("Filter plugins");
    search.setAttribute("aria-label", t("Filter plugins"));
    search.value = state.filter;
    search.addEventListener("input", () => {
      state.filter = search.value;
      updatePlugins();
    });
    pluginHead.append(pluginTitle, search);
    const groups = element("div", "groups");
    groups.setAttribute("role", "group");
    groups.setAttribute("aria-labelledby", pluginTitle.id);
    for (const group of state.model.groups) {
      const row = element("div", "group");
      row.append(element("div", "group-title", group.title));
      const chips = element("div", "chips");
      chips.append(...group.plugins.map(chip));
      row.append(chips);
      groups.append(row);
    }
    roving(groups, ".chip");
    groups.addEventListener("mouseleave", () => showPluginDetail(undefined));
    const none = element("p", "muted none", t("No plugin matches the filter."));
    const detail = element("p", "muted detail");
    detail.setAttribute("aria-live", "polite");
    const services = element("div", "services");
    plugins.append(pluginHead, groups, none, detail, services);

    // Options
    const options = element("section", "section");
    options.append(element("h2", "", t("Options")));
    const optionRow = element("div", "options");
    const python = field("python", t("Python version"), "", "python", "python");
    const docker = element("label", "check");
    const box = element("input");
    box.type = "checkbox";
    box.checked = state.values.docker;
    box.addEventListener("change", () => {
      state.values.docker = box.checked;
      changed();
    });
    const dockerText = element("span", "check-text");
    dockerText.append(
      element("span", "label", t("Dockerfile")),
      element("span", "hint", t("Also write a Dockerfile and a .dockerignore for spakky image.")),
    );
    docker.append(box, dockerText);
    optionRow.append(python.wrap, docker);
    const location = element("div", "field location");
    const locationLabel = element("label", "", t("Location"));
    locationLabel.htmlFor = "location";
    const locationRow = element("div", "location-row");
    const path = element("input", "input code");
    path.id = "location";
    path.readOnly = true;
    path.setAttribute("aria-describedby", "location-hint");
    const browse = button(t("Browse…"), "button secondary", () => send({ type: "browse" }), "folder-opened");
    locationRow.append(path, browse);
    const locationHint = element("div", "hint");
    locationHint.id = "location-hint";
    location.append(locationLabel, locationRow, locationHint);
    options.append(optionRow, location);

    // Create
    const footer = element("div", "footer");
    const submit = element("button", "button");
    submit.type = "submit";
    submit.append(icon("add"), element("span", "", t("Create Project")));
    const status = element("span", "muted footer-status");
    status.setAttribute("aria-live", "polite");
    footer.append(submit, status);

    main.append(names, templates, plugins, options, footer);

    const preview = element("aside", "preview");
    preview.setAttribute("aria-label", t("Preview"));
    layout.append(main, preview);
    page.append(header, layout);
    root.replaceChildren(page);

    form = { name, pack, python, cards, groups, none, detail, services, path, locationHint, submit, status, preview, search };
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
    showPluginDetail(undefined);
    const needy = state.model.groups
      .flatMap((group) => group.plugins)
      .filter((plugin) => plugin.needsService && selected(plugin.name));
    form.services.replaceChildren(
      ...needy.map((plugin) => {
        const notice = element("div", "notice warning");
        notice.append(
          icon("server"),
          element(
            "span",
            "",
            t("{0} connects to {1} when the application starts, so it needs one running.", plugin.name, plugin.needsService),
          ),
        );
        return notice;
      }),
    );
  }

  function updateDirectory() {
    form.path.value = state.directory;
  }

  function setHint(part, message, invalid) {
    part.hint.textContent = message;
    part.wrap.classList.toggle("invalid", invalid);
    part.input.setAttribute("aria-invalid", String(invalid));
  }

  function fileTree(rows) {
    const list = element("ul", "tree");
    for (const row of rows) {
      const item = element("li", row.folder ? "folder" : "file");
      item.style.paddingLeft = `${row.depth * INDENT_PX}px`;
      item.append(icon(row.folder ? "folder" : "file"), element("span", "code", row.name));
      list.append(item);
    }
    return list;
  }

  function previewBody(preview) {
    const body = element("div", "preview-body");
    const facts = element("dl", "facts");
    const fact = (label, value) => {
      facts.append(element("dt", "", label), element("dd", "code", value));
    };
    fact(t("Folder"), preview.directory);
    fact(t("Package"), preview.package);
    fact(t("Starts"), preview.run);
    fact("Python", preview.python);
    body.append(facts);
    const filesTitle = element("h2", "", t("Files"));
    filesTitle.append(element("span", "count", String(preview.fileCount)));
    body.append(filesTitle, fileTree(preview.files));
    const list = (title, names) => {
      if (names.length === 0) {
        return;
      }
      const heading = element("h2", "", title);
      heading.append(element("span", "count", String(names.length)));
      const items = element("ul", "packages");
      items.append(...names.map((name) => element("li", "code", name)));
      body.append(heading, items);
    };
    list(t("Runtime dependencies"), preview.dependencies);
    list(t("Development dependencies"), preview.devDependencies);
    return body;
  }

  function updatePlan() {
    if (!form) {
      return;
    }
    const plan = state.plan;
    const field = plan.status === "error" ? plan.field : undefined;
    setHint(form.name, field === "name" ? plan.message : "", field === "name");
    setHint(
      form.pack,
      field === "package" ? plan.message : t("Folder under src/. Empty: the project name in snake_case."),
      field === "package",
    );
    setHint(form.python, field === "python" ? plan.message : "", field === "python");
    form.pack.input.placeholder = plan.preview && !state.values.package ? plan.preview.package : "";
    form.python.input.placeholder = plan.preview?.python ?? "";
    form.locationHint.textContent =
      plan.status === "ok" ? t("The project folder will be {0}", plan.preview.directory) : "";
    form.submit.disabled = plan.status !== "ok";
    form.status.textContent =
      plan.status === "loading"
        ? t("Checking…")
        : plan.status === "idle"
          ? t("Enter a project name first.")
          : plan.status === "error"
            ? t("Fix what the preview reports first.")
            : "";

    const title = element("h2", "", t("Preview"));
    const parts = [title];
    if (plan.status === "loading") {
      title.append(icon("loading codicon-modifier-spin", t("Checking…")));
    }
    if (plan.status === "idle") {
      const empty = element("div", "state");
      empty.append(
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
      const body = previewBody(plan.preview);
      body.classList.toggle("stale", plan.status === "loading");
      parts.push(body);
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
  // The states without a form
  // ---------------------------------------------------------------------------

  function logBox() {
    const box = element("pre", "log code");
    box.setAttribute("role", "log");
    box.setAttribute("aria-label", t("Output of spakky init and uv"));
    box.tabIndex = 0;
    box.textContent = state.log.join("\n");
    return box;
  }

  function stage(iconName, iconClass, title, ...parts) {
    const page = element("div", "page stage");
    const head = element("h1", "stage-title");
    const mark = icon(iconName);
    mark.classList.add(...iconClass.split(" ").filter(Boolean));
    head.append(mark, element("span", "", title));
    page.append(head, ...parts);
    root.replaceChildren(page);
    return page;
  }

  function actions(...buttons) {
    const row = element("div", "actions");
    row.append(...buttons);
    return row;
  }

  function renderLoading() {
    const wait = element("p", "muted");
    wait.append(icon("loading codicon-modifier-spin"), ` ${t("Reading the templates and plugins from spakky catalog…")}`);
    root.replaceChildren(wait);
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
    root.replaceChildren(box);
  }

  function renderCreating() {
    const page = stage(
      "loading",
      "codicon-modifier-spin",
      t("Creating {0}…", state.creating),
      element("p", "muted", t("spakky init writes the files, then uv resolves and installs the dependencies. This can take a minute the first time.")),
      logBox(),
      actions(button(t("Cancel"), "button secondary", () => send({ type: "cancel" }), "close")),
    );
    page.setAttribute("aria-busy", "true");
    page.querySelector("button").focus();
  }

  function renderCreated() {
    const report = state.result;
    const summary = element("p", "");
    summary.append(
      report.fileCount === 1 ? t("{0} file in", report.fileCount) : t("{0} files in", report.fileCount),
      " ",
      element("span", "code", report.directory),
    );
    const open = actions(
      button(t("Open in New Window"), "button", () => send({ type: "open", how: "new" }), "empty-window"),
      button(t("Open in This Window"), "button secondary", () => send({ type: "open", how: "current" }), "folder-opened"),
      button(t("Add to Workspace"), "button secondary", () => send({ type: "open", how: "add" }), "new-folder"),
    );
    const next = element("ul", "next muted");
    for (const line of [
      t("Spakky: Run Application starts it with {0}.", report.run),
      t("Spakky: New... adds a use case, an entity or a controller."),
      t("The Plugins view adds what the project needs later."),
    ]) {
      next.append(element("li", "", line));
    }
    const output = element("details", "output");
    output.append(element("summary", "", t("Output of spakky init and uv")), logBox());
    stage("pass-filled", "passed", t("{0} is ready", report.project), summary, open, next, output);
    open.querySelector("button").focus();
  }

  function renderFailed() {
    const notice = element("div", "notice error");
    notice.setAttribute("role", "alert");
    notice.append(icon("error"), element("span", "", state.failure.message));
    const again = actions(
      button(t("Back to the Form"), "button", () => {
        state.phase = "form";
        render();
        requestPlan();
      }, "arrow-left"),
      button(t("Show Output"), "button secondary", () => send({ type: "output" })),
    );
    const title = state.failure.cancelled
      ? t("Creating {0} was cancelled", state.creating)
      : t("Could not create {0}", state.creating);
    const parts = state.failure.cancelled
      ? [element("p", "muted", t("The command was stopped. Files it had already written may remain in the project folder."))]
      : [notice];
    stage(state.failure.cancelled ? "circle-slash" : "error", state.failure.cancelled ? "" : "failed", title, ...parts, again, logBox());
    again.querySelector("button").focus();
  }

  function render() {
    form = undefined;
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
        if (state.phase === "form") {
          render();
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
        state.phase = "creating";
        render();
        break;
      case "created":
        state.result = message.result;
        state.phase = "created";
        vscode.setState(undefined);
        render();
        break;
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
