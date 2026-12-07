import * as vscode from "vscode";
import { Pod, PodDependency, PodsResult } from "./model";
import { groupPods, iconOf, problemsOf, testPodCount } from "./podGroups";
import { placeLocation } from "./places";
import { t } from "./text";

const DEFAULT_POD_ICON = "symbol-class";
/** Services are listed open while they are this few; more of them start closed, as an overview. */
const OPEN_SERVICES = 3;
const PROBLEM_COLOR = "list.warningForeground";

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

/** One row of the pod tree: a service, a kind of pod, a pod, a group under a pod, or a leaf. */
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
      title: t("Go to Definition"),
      arguments: [location.uri, { selection: location.range, preview: true } satisfies vscode.TextDocumentShowOptions],
    };
    return this;
  }
}

function pods(count: number): string {
  return count === 1 ? t("{0} pod", count) : t("{0} pods", count);
}

function problemCount(count: number): string {
  return count === 1 ? t("{0} problem", count) : t("{0} problems", count);
}

function counted(count: number, problems: number): string {
  return problems > 0 ? `${pods(count)} · ${problemCount(problems)}` : pods(count);
}

/**
 * Builds the rows of the pod tree from the answer to `spakky/pods`: services, the kinds of
 * pod in each, then the pods by name. Pods of tests and examples are listed when `withTests` is true.
 */
export function buildPodTree(result: PodsResult, withTests = false): PodItem[] {
  const services = groupPods(result.pods, withTests);
  return services.map((service) => {
    const kinds = service.kinds.map((group) => {
      const problems = group.pods.reduce((total, pod) => total + problemsOf(pod), 0);
      return new PodItem(
        `service:${service.service}/kind:${group.kind.key}`,
        t(group.kind.label),
        group.pods.map((pod) => podItem(result.root, pod)),
        {
          description: problems > 0 ? `${group.pods.length} · ${problemCount(problems)}` : `${group.pods.length}`,
          icon: group.kind.icon,
        },
      );
    });
    const item = new PodItem(`service:${service.service}`, service.name, kinds, {
      description: [service.parent, counted(service.pods, service.problems)].filter(Boolean).join(" · "),
      icon: "folder-library",
      tooltip: new vscode.MarkdownString(`**${service.service}** — ${counted(service.pods, service.problems)}`),
    });
    if (services.length <= OPEN_SERVICES) {
      item.collapsibleState = vscode.TreeItemCollapsibleState.Expanded;
    }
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
    `**${dependency.name}**: \`${dependency.type}\`\n\n${single ? t("Injects **{0}**", single.name) : t(state.words)}`,
  );
  const item = new PodItem(id, dependency.name, candidates, {
    description: single ? single.name : `${dependency.type} · ${t(dependency.state)}`,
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
    groups.push(new PodItem(`${id}/dependencies`, t("Dependencies"), needs, { description: `${needs.length}`, icon: "arrow-down" }));
  }
  if (users.length > 0) {
    groups.push(new PodItem(`${id}/uses`, t("Injected into"), users, { description: `${users.length}`, icon: "arrow-up" }));
  }
  const tooltip = new vscode.MarkdownString(
    [
      `**${pod.name}** — \`${pod.stereotype}\`${pod.primary ? ", primary" : ""}`,
      `\`${pod.place.path}:${pod.place.line}\``,
      t("Dependencies: {0} · Injected into: {1}", pod.dependencies.length, pod.injectedInto.length),
    ].join("\n\n"),
  );
  const problems = problemsOf(pod);
  const notes = [pod.stereotype];
  if (pod.primary) {
    notes.push("primary");
  }
  if (pod.test) {
    notes.push(t("test"));
  }
  if (problems > 0) {
    notes.push(problemCount(problems));
  }
  const item = new PodItem(id, pod.name, groups, {
    description: notes.join(" · "),
    icon: iconOf(pod),
    color: problems > 0 ? PROBLEM_COLOR : undefined,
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
  private result: PodsResult | null = null;
  private withTests = false;

  show(result: PodsResult | null): void {
    this.result = result;
    this.rebuild();
  }

  /** Lists the pods of tests and examples too, or leaves them out again. */
  showTests(withTests: boolean): void {
    this.withTests = withTests;
    this.rebuild();
  }

  /** How many pods of tests and examples the view leaves out now. */
  get hiddenTests(): number {
    return this.result && !this.withTests ? testPodCount(this.result.pods) : 0;
  }

  /** Every pod of the last answer, whether the view lists it or not. */
  get pods(): readonly Pod[] {
    return this.result?.pods ?? [];
  }

  /** URI of the analyzed root, which the places of the pods are relative to. */
  get root(): string | undefined {
    return this.result?.root;
  }

  private rebuild(): void {
    this.roots = this.result ? buildPodTree(this.result, this.withTests) : [];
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
