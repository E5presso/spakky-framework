import * as vscode from "vscode";
import { Pod, PodDependency, PodsResult } from "./model";
import { placeLocation } from "./places";

/** Product icon of each stereotype the analyzer names; any other pod gets the class icon. */
const STEREOTYPE_ICONS: Record<string, string> = {
  UseCase: "play",
  Controller: "plug",
  ApiController: "globe",
  GrpcController: "plug",
  CliController: "terminal",
  Repository: "database",
  Configuration: "gear",
  EventHandler: "symbol-event",
  TaskHandler: "checklist",
  Aspect: "layers",
  AsyncAspect: "layers",
  Agent: "hubot",
};
const DEFAULT_POD_ICON = "symbol-class";

/** How each injection state reads in the tree: icon, colour of the icon, and words. */
const STATES: Record<string, { icon: string; color?: string; words: string }> = {
  resolved: { icon: "arrow-right", words: "one pod is injected" },
  collection: { icon: "list-unordered", words: "every pod of the type is injected as a collection" },
  qualified: { icon: "filter", words: "its Qualifier chooses a pod when the application starts" },
  ambiguous: { icon: "error", color: "list.errorForeground", words: "several pods fit and none is chosen" },
  missing: { icon: "warning", color: "list.warningForeground", words: "no pod in this workspace provides the type" },
  external: { icon: "package", words: "provided outside this workspace" },
};

/** Context value of the rows that offer "Show Injections" inline. */
const INJECTED_POD_CONTEXT = "spakky.pod.injected";

/** One row of the pod tree: a service, a pod, a group under a pod, or a leaf. */
export class PodItem extends vscode.TreeItem {
  /** Where the row leads: its own definition. */
  location?: vscode.Location;
  /** Where the pod of the row is injected. */
  injections: vscode.Location[] = [];
  /** The row this one is listed under; undefined for a service. */
  parent?: PodItem;

  /**
   * `id` stays the same across analyses, so the view keeps what is expanded and selected after a save.
   */
  constructor(
    id: string,
    label: string,
    readonly children: PodItem[],
    options: { description?: string; icon?: string; color?: string; tooltip?: vscode.MarkdownString } = {},
  ) {
    super(
      label,
      children.length > 0 ? vscode.TreeItemCollapsibleState.Collapsed : vscode.TreeItemCollapsibleState.None,
    );
    this.id = id;
    for (const child of children) {
      child.parent = this;
    }
    this.description = options.description;
    this.tooltip = options.tooltip;
    if (options.icon) {
      this.iconPath = new vscode.ThemeIcon(
        options.icon,
        options.color ? new vscode.ThemeColor(options.color) : undefined,
      );
    }
  }

  /** Makes a click on the row open this location, as the Outline view does. */
  leadsTo(location: vscode.Location): this {
    this.location = location;
    this.command = {
      command: "vscode.open",
      title: "Go to Definition",
      arguments: [location.uri, { selection: location.range, preview: true } satisfies vscode.TextDocumentShowOptions],
    };
    return this;
  }
}

function plural(count: number, one: string, many = `${one}s`): string {
  return `${count} ${count === 1 ? one : many}`;
}

/** Builds the rows of the pod tree from the answer to `spakky/pods`: services, then their pods. */
export function buildPodTree(result: PodsResult): PodItem[] {
  const services = new Map<string, Pod[]>();
  for (const pod of result.pods) {
    services.set(pod.service, [...(services.get(pod.service) ?? []), pod]);
  }
  return [...services.entries()]
    .sort(([left], [right]) => left.localeCompare(right))
    .map(([service, pods]) => {
      const item = new PodItem(
        `service:${service}`,
        service,
        pods.map((pod) => podItem(result.root, pod)),
        { description: plural(pods.length, "pod"), icon: "folder-library" },
      );
      item.collapsibleState = vscode.TreeItemCollapsibleState.Expanded;
      return item;
    });
}

function dependencyItem(root: string, owner: string, dependency: PodDependency): PodItem {
  const id = `${owner}/dependency:${dependency.name}`;
  const state = STATES[dependency.state] ?? { icon: "question", words: dependency.state };
  const single = dependency.pods.length === 1 ? dependency.pods[0] : undefined;
  const candidates = single
    ? []
    : dependency.pods.map((candidate) =>
        new PodItem(`${id}/${candidate.id}`, candidate.name, [], { icon: DEFAULT_POD_ICON }).leadsTo(
          placeLocation(root, candidate.place),
        ),
      );
  const tooltip = new vscode.MarkdownString(
    `**${dependency.name}**: \`${dependency.type}\`\n\n${single ? `Injects **${single.name}**` : state.words}`,
  );
  const item = new PodItem(id, dependency.name, candidates, {
    description: single ? single.name : `${dependency.type} · ${dependency.state}`,
    icon: state.icon,
    color: state.color,
    tooltip,
  });
  return item.leadsTo(placeLocation(root, single ? single.place : dependency.place));
}

function podItem(root: string, pod: Pod): PodItem {
  const id = `pod:${pod.id}`;
  const needs = pod.dependencies.map((dependency) => dependencyItem(root, id, dependency));
  const users = pod.injectedInto.map((use) =>
    new PodItem(`${id}/use:${use.id}:${use.parameter}`, use.name, [], {
      description: use.parameter,
      icon: "arrow-left",
    }).leadsTo(placeLocation(root, use.place)),
  );
  const groups: PodItem[] = [];
  if (needs.length > 0) {
    groups.push(new PodItem(`${id}/dependencies`, "Dependencies", needs, { description: `${needs.length}`, icon: "arrow-down" }));
  }
  if (users.length > 0) {
    groups.push(new PodItem(`${id}/uses`, "Injected into", users, { description: `${users.length}`, icon: "arrow-up" }));
  }
  const tooltip = new vscode.MarkdownString(
    [
      `**${pod.name}** — \`${pod.stereotype}\` pod${pod.primary ? ", primary" : ""}`,
      `\`${pod.place.path}:${pod.place.line}\``,
      `${plural(pod.dependencies.length, "dependency", "dependencies")} · injected into ${plural(pod.injectedInto.length, "place")}`,
    ].join("\n\n"),
  );
  const item = new PodItem(id, pod.name, groups, {
    description: pod.primary ? `${pod.stereotype} · primary` : pod.stereotype,
    icon: STEREOTYPE_ICONS[pod.stereotype] ?? DEFAULT_POD_ICON,
    tooltip,
  });
  item.injections = pod.injectedInto.map((use) => placeLocation(root, use.place));
  if (item.injections.length > 0) {
    item.contextValue = INJECTED_POD_CONTEXT;
  }
  return item.leadsTo(placeLocation(root, pod.place));
}

/** Feeds the "Pods" view; `show` replaces what it lists. */
export class PodTree implements vscode.TreeDataProvider<PodItem> {
  private readonly changed = new vscode.EventEmitter<void>();
  readonly onDidChangeTreeData = this.changed.event;
  private roots: PodItem[] = [];

  show(result: PodsResult | null): void {
    this.roots = result ? buildPodTree(result) : [];
    this.changed.fire();
  }

  getTreeItem(item: PodItem): vscode.TreeItem {
    return item;
  }

  getChildren(item?: PodItem): PodItem[] {
    return item ? item.children : this.roots;
  }

  getParent(item: PodItem): PodItem | undefined {
    return item.parent;
  }
}
