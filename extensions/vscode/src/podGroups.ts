import { Pod } from "./model";

/** One kind of pod the tree lists together, with the product icon of its rows. */
export interface PodKind {
  key: string;
  label: string;
  icon: string;
}

const CONTROLLERS: PodKind = { key: "controllers", label: "Controllers", icon: "plug" };
const USE_CASES: PodKind = { key: "use-cases", label: "Use Cases", icon: "play" };
const EVENT_HANDLERS: PodKind = { key: "event-handlers", label: "Event Handlers", icon: "symbol-event" };
const TASK_HANDLERS: PodKind = { key: "task-handlers", label: "Task Handlers", icon: "checklist" };
const REPOSITORIES: PodKind = { key: "repositories", label: "Repositories", icon: "database" };
const AGENTS: PodKind = { key: "agents", label: "Agents", icon: "hubot" };
const ASPECTS: PodKind = { key: "aspects", label: "Aspects", icon: "layers" };
const CONFIGURATIONS: PodKind = { key: "configurations", label: "Configurations", icon: "gear" };
const PLAIN_PODS: PodKind = { key: "pods", label: "Pods", icon: "symbol-class" };

/** The order the kinds are listed in: from what receives a request down to what serves the others. */
export const POD_KINDS: readonly PodKind[] = [
  CONTROLLERS,
  USE_CASES,
  EVENT_HANDLERS,
  TASK_HANDLERS,
  REPOSITORIES,
  AGENTS,
  ASPECTS,
  CONFIGURATIONS,
  PLAIN_PODS,
];

/** Kind of each stereotype decorator, by its name in lower case without underscores. */
const KIND_OF_STEREOTYPE: Record<string, PodKind> = {
  controller: CONTROLLERS,
  apicontroller: CONTROLLERS,
  grpccontroller: CONTROLLERS,
  clicontroller: CONTROLLERS,
  usecase: USE_CASES,
  eventhandler: EVENT_HANDLERS,
  taskhandler: TASK_HANDLERS,
  repository: REPOSITORIES,
  agent: AGENTS,
  aspect: ASPECTS,
  asyncaspect: ASPECTS,
  configuration: CONFIGURATIONS,
};

/** Icons of the stereotypes that differ from the icon of their kind. */
const STEREOTYPE_ICONS: Record<string, string> = {
  apicontroller: "globe",
  clicontroller: "terminal",
};

/** Injection states the analyzer reports as a problem. */
const PROBLEM_STATES = ["ambiguous", "missing"];

function normalized(stereotype: string): string {
  return stereotype.toLowerCase().replace(/_/g, "");
}

/** Kind of a pod: `UseCase` and `use_case` are the same kind; an unknown decorator is a plain pod. */
export function kindOf(pod: Pod): PodKind {
  return KIND_OF_STEREOTYPE[normalized(pod.stereotype)] ?? PLAIN_PODS;
}

export function iconOf(pod: Pod): string {
  return STEREOTYPE_ICONS[normalized(pod.stereotype)] ?? kindOf(pod).icon;
}

/** How many constructor parameters of the pod get no pod, or several with none chosen. */
export function problemsOf(pod: Pod): number {
  // The analyzer reports nothing inside tests: a test puts the pods it needs into its own container.
  if (pod.test) {
    return 0;
  }
  return pod.dependencies.filter((dependency) => PROBLEM_STATES.includes(dependency.state)).length;
}

/** The pods of one kind inside a service, by name. */
export interface KindGroup {
  kind: PodKind;
  pods: Pod[];
}

/** One service of the workspace with its pods by kind. */
export interface ServiceGroup {
  /** Path of the service under the workspace root, such as `apps/billing`. */
  service: string;
  /** Last part of the path, which names the service. */
  name: string;
  /** The path before the name; empty when the service is directly under the root. */
  parent: string;
  kinds: KindGroup[];
  pods: number;
  problems: number;
}

/**
 * Sorts the pods into services, then kinds, then names.
 *
 * Pods of tests and examples are left out unless `withTests` is true.
 */
export function groupPods(pods: readonly Pod[], withTests: boolean): ServiceGroup[] {
  const services = new Map<string, Pod[]>();
  for (const pod of pods) {
    if (pod.test && !withTests) {
      continue;
    }
    services.set(pod.service, [...(services.get(pod.service) ?? []), pod]);
  }
  return [...services.entries()]
    .sort(([left], [right]) => left.localeCompare(right))
    .map(([service, members]) => {
      const cut = service.lastIndexOf("/");
      const kinds = POD_KINDS.map((kind) => ({
        kind,
        pods: members
          .filter((pod) => kindOf(pod) === kind)
          .sort((left, right) => left.name.localeCompare(right.name) || left.id.localeCompare(right.id)),
      })).filter((group) => group.pods.length > 0);
      return {
        service,
        name: service.slice(cut + 1),
        parent: cut < 0 ? "" : service.slice(0, cut),
        kinds,
        pods: members.length,
        problems: members.reduce((total, pod) => total + problemsOf(pod), 0),
      };
    });
}

/** How many pods `groupPods` leaves out when tests are hidden. */
export function testPodCount(pods: readonly Pod[]): number {
  return pods.filter((pod) => pod.test).length;
}
