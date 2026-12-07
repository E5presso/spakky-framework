/** Shapes of the answers `spakky-analyzer serve` gives to the extension's own requests. */

export interface Place {
  path: string;
  /** 1-based line. */
  line: number;
}

export interface PodReference {
  id: string;
  name: string;
  place: Place;
}

export interface PodDependency {
  name: string;
  type: string;
  state: string;
  place: Place;
  pods: PodReference[];
}

export interface PodUse extends PodReference {
  parameter: string;
}

export interface Pod extends PodReference {
  stereotype: string;
  service: string;
  primary: boolean;
  /** Declared in a test or an example, whose container is its own. */
  test: boolean;
  dependencies: PodDependency[];
  injectedInto: PodUse[];
}

/** Answer to `spakky/pods`. */
export interface PodsResult {
  root: string;
  pods: Pod[];
}

export interface FlowNode {
  kind: string;
  service: string;
  name: string;
  receives: string | null;
  emits: string[];
  place: Place;
}

/** Answer to `spakky/eventflow/focus`. */
export interface Focus {
  root: string;
  node: FlowNode;
  before: FlowNode[][];
  after: FlowNode[][];
  rollback: { event: string; handlers: FlowNode[] }[];
  cycles: string[];
}

/** What the event-flow panel draws. */
export type FlowState =
  | { kind: "loading" }
  | { kind: "empty" }
  | { kind: "error" }
  | { kind: "flow"; focus: Focus; stale: boolean };
