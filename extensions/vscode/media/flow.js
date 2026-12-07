// Draws the event-flow panel from the state the extension posts. No state is computed here.
(function () {
  const vscode = acquireVsCodeApi();
  const root = document.getElementById("root");
  let lastShown = "";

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
      node.setAttribute("aria-label", title);
    } else {
      node.setAttribute("aria-hidden", "true");
    }
    return node;
  }

  function steps(count, direction) {
    return `${count} step${count === 1 ? "" : "s"} ${direction}`;
  }

  /** Events of the cycles the focused handler is in: "A -> B -> A" names A and B. */
  function cycleEvents(cycles) {
    const events = new Set();
    for (const cycle of cycles) {
      for (const event of cycle.split(" -> ")) {
        events.add(event);
      }
    }
    return events;
  }

  function inCycle(node, events) {
    return node.receives !== null && events.has(node.receives) && node.emits.some((event) => events.has(event));
  }

  function card(focusRoot, node, options) {
    const button = element("button", "card");
    button.type = "button";
    const kind =
      node.kind === "on_fault" ? "Fault handler" : node.kind === "on_event" ? "Event handler" : "Use case";
    button.title = `${kind} ${node.name} — ${node.place.path}:${node.place.line}`;
    button.addEventListener("click", () => vscode.postMessage({ type: "open", root: focusRoot, place: node.place }));
    if (options.here) {
      button.classList.add("here");
      button.setAttribute("aria-current", "true");
    }
    const head = element("div", "card-head");
    head.append(icon(node.kind === "on_fault" ? "discard" : node.kind === "on_event" ? "symbol-event" : "play"));
    // "SearchIndexHandler.index": the class on the first line, the method with the service below.
    const split = node.name.lastIndexOf(".");
    const owner = split < 0 ? node.name : node.name.slice(0, split);
    const method = split < 0 ? "" : node.name.slice(split + 1);
    head.append(element("span", "card-name", owner));
    if (options.cycle) {
      button.classList.add("cycle");
      const mark = icon("sync", "In an event cycle");
      mark.classList.add("cycle-mark");
      head.append(mark);
    }
    const where = element("div", "card-service");
    if (method) {
      where.append(element("span", "code", method), document.createTextNode(" · "));
    }
    where.append(document.createTextNode(node.service));
    button.append(head, where);
    const events = element("dl", "events");
    if (node.receives !== null) {
      const name = node.kind === "on_fault" ? `${node.receives}.fault` : node.receives;
      const value = element("dd", "", name);
      value.title = name;
      events.append(element("dt", "", "receives"), value);
    }
    for (const event of node.emits) {
      const value = element("dd", "", event);
      value.title = event;
      events.append(element("dt", "", "emits"), value);
    }
    if (events.childElementCount > 0) {
      button.append(events);
    }
    return button;
  }

  function column(title, cards) {
    const node = element("div", "column");
    node.append(element("div", "column-title", title), ...cards);
    return node;
  }

  function renderFlow(state) {
    const focus = state.focus;
    const events = cycleEvents(focus.cycles);
    const nodes = [];
    if (state.stale) {
      const notice = element("div", "notice");
      notice.append(
        icon("info"),
        element("span", "", "A file does not parse, so this is the flow of the last analysis that succeeded."),
      );
      nodes.push(notice);
    }
    for (const cycle of focus.cycles) {
      const notice = element("div", "notice cycle");
      notice.setAttribute("role", "alert");
      const text = element("span", "", "Event cycle: ");
      text.append(element("span", "code", cycle.split(" -> ").join(" → ")));
      notice.append(icon("sync"), text);
      nodes.push(notice);
    }

    nodes.push(element("h2", "", "Flow"));
    const flow = element("div", "flow");
    const columns = [];
    const before = [...focus.before].reverse();
    before.forEach((hop, index) => {
      const cards = hop.map((node) => card(focus.root, node, { cycle: inCycle(node, events) }));
      columns.push(column(steps(before.length - index, "before"), cards));
    });
    columns.push(column("At the cursor", [card(focus.root, focus.node, { here: true, cycle: inCycle(focus.node, events) })]));
    focus.after.forEach((hop, index) => {
      const cards = hop.map((node) => card(focus.root, node, { cycle: inCycle(node, events) }));
      columns.push(column(steps(index + 1, "after"), cards));
    });
    columns.forEach((item, index) => {
      if (index > 0) {
        const arrow = element("div", "arrow");
        arrow.append(icon("arrow-right"));
        flow.append(arrow);
      }
      flow.append(item);
    });
    nodes.push(flow);

    nodes.push(element("h2", "", "If this fails"));
    if (focus.rollback.length === 0) {
      nodes.push(element("p", "muted", "This method receives no event, so nothing is undone when it fails."));
    } else {
      const list = element("ol", "faults");
      for (const step of focus.rollback) {
        const item = element("li", "fault");
        const name = element("span", "fault-name", `${step.event}.fault`);
        name.title = `${step.event}.fault`;
        item.append(name);
        if (step.handlers.length === 0) {
          const none = element("span", "not-undone muted");
          none.append(icon("warning"), document.createTextNode(" No @on_fault handler undoes this, so nothing before it is undone."));
          item.append(none);
        }
        for (const handler of step.handlers) {
          item.append(card(focus.root, handler, {}));
        }
        list.append(item);
      }
      nodes.push(list);
    }

    const legend = element("div", "legend");
    const here = element("span");
    here.append(element("span", "swatch here"), document.createTextNode("Method at the cursor"));
    const cycle = element("span");
    cycle.append(element("span", "swatch cycle"), document.createTextNode("In an event cycle"));
    const handler = element("span");
    handler.append(icon("symbol-event"), document.createTextNode(" Event handler"));
    const entry = element("span");
    entry.append(icon("play"), document.createTextNode(" Use case"));
    const fault = element("span");
    fault.append(icon("discard"), document.createTextNode(" Fault handler"));
    legend.append(here, cycle, handler, entry, fault);
    nodes.push(legend);
    return nodes;
  }

  function command(label, id) {
    const button = element("button", "link", label);
    button.type = "button";
    button.addEventListener("click", () => vscode.postMessage({ type: "command", command: id }));
    return button;
  }

  function renderState(state) {
    const box = element("div", "state");
    if (state.kind === "loading") {
      const line = element("p", "muted");
      line.append(icon("loading codicon-modifier-spin"), document.createTextNode(" Reading the event flow…"));
      box.append(line);
    } else if (state.kind === "empty") {
      box.append(
        element("p", "state-title", "No event flow at the cursor"),
        element(
          "p",
          "muted",
          "Put the cursor inside an @on_event or @on_fault handler, or inside the run method of a use case that emits an event.",
        ),
      );
    } else {
      box.append(
        element("p", "state-title", "The Spakky server is not running"),
        element("p", "muted", "The event flow is read by spakky-analyzer. The Spakky output says why it is not running."),
      );
      const actions = element("p");
      actions.append(
        command("Restart Server", "spakky.restartServer"),
        document.createTextNode(" · "),
        command("Show Output", "spakky.showOutput"),
      );
      box.append(actions);
    }
    return [box];
  }

  function render(state) {
    const flow = root.querySelector(".flow");
    const scroll = flow ? flow.scrollLeft : 0;
    root.replaceChildren(...(state.kind === "flow" ? renderFlow(state) : renderState(state)));
    const next = root.querySelector(".flow");
    const shown = state.kind === "flow" ? `${state.focus.node.place.path}:${state.focus.node.place.line}` : "";
    if (next && shown === lastShown) {
      // The same method after a save: stay where the reader scrolled to.
      next.scrollLeft = scroll;
    } else if (next) {
      // Another method: bring it into view, moving as little as possible.
      next.querySelector(".card.here").scrollIntoView({ inline: "nearest", block: "nearest" });
    }
    lastShown = shown;
    vscode.setState(state);
  }

  window.addEventListener("message", (event) => render(event.data));
  render(vscode.getState() ?? { kind: "loading" });
})();
