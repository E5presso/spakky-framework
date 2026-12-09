//! Stage 3: the pods of a project and which pod each constructor parameter receives.

use std::collections::{BTreeSet, HashMap};
use std::fmt::Write;

use ruff_python_ast::{Decorator, Expr, Operator, Parameters, Stmt};
use ruff_python_parser::parse_expression;
use ruff_text_size::Ranged;
use serde::Serialize;
use serde_json::{Value, json};

use crate::live::{LivePod, LivePods, same_name};
use crate::places::{
    AMBIGUOUS_INJECTION, Finding, Hint, Insertion, Lens, LensAction, MISSING_POD, POD_CYCLE, Place,
    Related, Severity, arguments,
};
use crate::projects::Projects;
use crate::source::Module;
use crate::symbols::{ClassSymbol, SymbolTable};
use crate::text::Language;

/// Decorators that register a pod, lower-cased with underscores removed.
const POD_DECORATORS: [&str; 13] = [
    "pod",
    "controller",
    "usecase",
    "configuration",
    "repository",
    "eventhandler",
    "taskhandler",
    "aspect",
    "asyncaspect",
    "agent",
    "apicontroller",
    "grpccontroller",
    "clicontroller",
];
const PRIMARY_DECORATOR: &str = "primary";
const ANNOTATED: &str = "Annotated";
const OPTIONAL: &str = "Optional";
const QUALIFIER: &str = "Qualifier";
const NAME_KEYWORD: &str = "name";
const CONSTRUCTOR: &str = "__init__";
const SINGLE_ELEMENT_COLLECTIONS: [&str; 5] = ["list", "tuple", "set", "frozenset", "Sequence"];
const KEYED_COLLECTIONS: [&str; 2] = ["dict", "Mapping"];
/// `self` or `cls`, the first parameter of a constructor.
const RECEIVER: usize = 1;
const PRIMARY_CLASS: &str = "Primary";
const PRIMARY_IMPORT: &str = "from spakky.core.pod.annotations.primary import Primary\n";
/// Format seconds as milliseconds with one decimal.
pub fn milliseconds(seconds: f64) -> String {
    format!("{:.1}", seconds * 1000.0)
}

/// Markdown between the hovers of two parameters that share a line.
const RULE: &str = "\n\n---\n\n";
const PARAGRAPH: &str = "\n\n";

/// Why the container injects the pod it chose for a parameter.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum ChoiceReason {
    /// No single pod is chosen; `DependencyState` says what happens instead.
    NotChosen,
    /// One pod provides the requested type.
    OnlyCandidate,
    /// Several pods provide the type and exactly one is marked `@Primary`.
    Primary,
    /// Several pods provide the type and one has the parameter's name.
    Name,
    /// The parameter is in a project several applications are built from, and
    /// each application's container injects a pod of its own.
    Application,
}

/// What was decorated to declare a pod.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum PodKind {
    Class,
    Function,
}

/// What the container would do with one constructor parameter.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize)]
#[serde(rename_all = "lowercase")]
pub enum DependencyState {
    /// Exactly one pod is chosen.
    Resolved,
    /// Every matching pod is injected as a list, tuple, or dict.
    Collection,
    /// A `Qualifier` picks among the candidates at runtime.
    Qualified,
    /// Several pods match and none is chosen by `@Primary` or by name.
    Ambiguous,
    /// The type is declared in this workspace and no pod provides it.
    Missing,
    /// The type is declared outside this workspace, so its pod is too.
    External,
}

/// One constructor parameter of a pod.
#[derive(Clone, Debug)]
pub struct Dependency {
    pub name: String,
    /// Name of the requested type as written, without `Annotated` or `| None`.
    pub type_name: String,
    pub place: Place,
    /// Byte offsets within the line where the parameter starts and ends.
    pub column: u32,
    pub end_column: u32,
    /// Line and UTF-16 column where the parameter ends, where an editor writes its hint.
    pub end: (u32, u32),
    /// Qualified name of the requested type; empty when it is not a name.
    requested: String,
    /// Indexes of the pods that provide the requested type.
    pub candidates: Vec<usize>,
    /// Indexes of the pods injected: one when resolved, all for a collection.
    pub chosen: Vec<usize>,
    /// Each chosen pod with the application whose container injects it; None
    /// when the workspace is taken as one container.
    chosen_in: Vec<(usize, Option<String>)>,
    pub state: DependencyState,
    /// Rule that picked the pod in `chosen`; meaningful when the state is resolved.
    pub reason: ChoiceReason,
}

/// One class or function registered as a pod.
#[derive(Clone, Debug)]
pub struct PodInfo {
    /// Qualified name of the class or function.
    pub identifier: String,
    pub name: String,
    pub kind: PodKind,
    /// Decorator that registered it, as written (`UseCase`, `use_case`, `Pod`).
    pub stereotype: String,
    pub service: String,
    pub place: Place,
    pub primary: bool,
    /// `name=` given to the decorator; empty when none was given.
    pub pod_name: String,
    /// The pod's own type and every base type it can be injected as.
    pub provides: BTreeSet<String>,
    pub dependencies: Vec<Dependency>,
    /// Edits that put `@Primary()` above the pod's first decorator, with the
    /// import of `Primary` when the pod's file does not have it.
    pub mark_primary: Vec<Insertion>,
}

struct Request {
    type_name: String,
    requested: String,
    optional: bool,
    collection: bool,
    qualified: bool,
}

/// The pods of a workspace and the injections between them, ordered by path and line.
pub struct PodGraph {
    pub pods: Vec<PodInfo>,
    /// Language of the lenses, hints, hovers and diagnostics; English unless set.
    pub language: Language,
}

impl PodGraph {
    /// Find the pods of the modules and resolve what each one is given.
    ///
    /// The whole workspace is taken as one container.
    pub fn analyze(table: &SymbolTable<'_>) -> Self {
        Self::analyze_within(table, &Projects::default())
    }

    /// Find the pods of the modules and resolve what each one is given in the
    /// container of every application that holds it.
    pub fn analyze_within(table: &SymbolTable<'_>, projects: &Projects) -> Self {
        let mut pods = Declarations { table }.declared();
        let mut providers: HashMap<&str, Vec<usize>> = HashMap::new();
        for (index, pod) in pods.iter().enumerate() {
            for provided in &pod.provides {
                providers.entry(provided.as_str()).or_default().push(index);
            }
        }
        let resolved: Vec<Vec<Dependency>> = pods
            .iter()
            .map(|pod| {
                pod.dependencies
                    .iter()
                    .map(|dependency| {
                        Self::resolved(table, &pods, &providers, projects, pod, dependency)
                    })
                    .collect()
            })
            .collect();
        for (pod, dependencies) in pods.iter_mut().zip(resolved) {
            pod.dependencies = dependencies;
        }
        Self::ordered(pods)
    }

    /// Sort the pods by place and renumber the indexes that point at them.
    fn ordered(pods: Vec<PodInfo>) -> Self {
        let mut order: Vec<usize> = (0..pods.len()).collect();
        order.sort_by(|left, right| pods[*left].place.cmp(&pods[*right].place));
        let mut position = vec![0; pods.len()];
        for (new, old) in order.iter().enumerate() {
            position[*old] = new;
        }
        let mut slots: Vec<Option<PodInfo>> = pods.into_iter().map(Some).collect();
        let pods = order
            .iter()
            .filter_map(|old| slots[*old].take())
            .map(|mut pod| {
                for dependency in &mut pod.dependencies {
                    for index in dependency
                        .candidates
                        .iter_mut()
                        .chain(&mut dependency.chosen)
                        .chain(dependency.chosen_in.iter_mut().map(|(index, _)| index))
                    {
                        *index = position[*index];
                    }
                }
                pod
            })
            .collect();
        Self {
            pods,
            language: Language::default(),
        }
    }

    /// Choose among the pods that provide the requested type, as the container does.
    ///
    /// Each application starts a container of its own, so the choice is made
    /// once for every application that holds the pod with the parameter.
    fn resolved(
        table: &SymbolTable<'_>,
        pods: &[PodInfo],
        providers: &HashMap<&str, Vec<usize>>,
        projects: &Projects,
        owner: &PodInfo,
        dependency: &Dependency,
    ) -> Dependency {
        // 테스트와 예제의 pod는 그 파일이 직접 만든 컨테이너에만 들어가므로,
        // 애플리케이션 코드의 주입 후보가 되지 않는다.
        let from_test = owner.place.is_test_code();
        let provided: Vec<usize> = providers
            .get(dependency.requested.as_str())
            .cloned()
            .unwrap_or_default()
            .into_iter()
            .filter(|candidate| from_test || !pods[*candidate].place.is_test_code())
            .collect();
        let applications = projects.applications_of(&owner.service);
        let held: Vec<Vec<usize>> = applications
            .iter()
            .map(|application| {
                provided
                    .iter()
                    .copied()
                    .filter(|c| projects.holds(application, &pods[*c].service))
                    .collect()
            })
            // 그 타입의 pod가 자기 자신뿐인 애플리케이션은 이 pod를 쓰지 않는 것으로 본다.
            // 자기와 같은 타입을 감싸는 pod가 자기를 받는 가짜 순환을 막는다.
            .map(|held: Vec<usize>| match held.as_slice() {
                [only]
                    if dependency.state != DependencyState::Collection
                        && std::ptr::eq(&pods[*only], owner) =>
                {
                    Vec::new()
                }
                _ => held,
            })
            .collect();
        // 어느 애플리케이션에도 그 타입의 pod가 없으면 프로젝트의 의존 관계를 다 읽지
        // 못한 것일 수 있으므로, 전처럼 작업 폴더 전체를 한 컨테이너로 본다.
        let (containers, scopes): (Vec<Vec<usize>>, Vec<Option<String>>) =
            if held.iter().all(Vec::is_empty) {
                (vec![provided.clone()], vec![None])
            } else {
                let scopes = applications
                    .iter()
                    .map(|application| Some((*application).to_owned()))
                    .collect();
                (held, scopes)
            };
        let mut candidates: Vec<usize> = containers.iter().flatten().copied().collect();
        candidates.sort_unstable();
        candidates.dedup();
        let mut chosen = Vec::new();
        let mut chosen_in: Vec<(usize, Option<String>)> = Vec::new();
        let mut state = dependency.state;
        let mut reason = ChoiceReason::NotChosen;
        if state == DependencyState::Collection {
            chosen = candidates.clone();
            for (held, scope) in containers.iter().zip(&scopes) {
                chosen_in.extend(held.iter().map(|picked| (*picked, scope.clone())));
            }
        } else if candidates.is_empty() {
            let optional = state == DependencyState::External;
            let declared_here = table.class(&dependency.requested).is_some();
            state = if declared_here && !optional {
                DependencyState::Missing
            } else {
                DependencyState::External
            };
        } else if state != DependencyState::Qualified {
            // 그 타입의 pod가 없는 애플리케이션은 이 pod를 컨테이너에 넣지 않는 것으로 본다.
            let filled: Vec<(&Vec<usize>, &Option<String>)> = containers
                .iter()
                .zip(&scopes)
                .filter(|(held, _)| !held.is_empty())
                .collect();
            let picks: Vec<Option<(usize, ChoiceReason)>> = filled
                .iter()
                // 애플리케이션 안에서 고를 수 없어도 작업 폴더 전체에서는 고를 수 있으면
                // (다른 프로젝트의 `@Primary`), 읽지 못한 의존 관계가 있다고 보고 그 pod를 고른다.
                .map(|(held, _)| {
                    Self::pick(pods, &dependency.name, held)
                        .or_else(|| Self::pick(pods, &dependency.name, &provided))
                })
                .collect();
            if let Some(undecided) = filled.iter().zip(&picks).find(|(_, pick)| pick.is_none()) {
                state = DependencyState::Ambiguous;
                candidates = undecided.0.0.clone();
            } else {
                state = DependencyState::Resolved;
                chosen = picks.iter().flatten().map(|(picked, _)| *picked).collect();
                chosen.sort_unstable();
                chosen.dedup();
                chosen_in = filled
                    .iter()
                    .zip(&picks)
                    .filter_map(|((_, scope), pick)| Some((pick.as_ref()?.0, (*scope).clone())))
                    .collect();
                // 작업 폴더 전체에서 고른 pod는 그 애플리케이션의 후보에 없으므로 후보에 더한다.
                if chosen.iter().any(|picked| !candidates.contains(picked)) {
                    candidates = provided.clone();
                }
                let rules: Vec<ChoiceReason> = picks.iter().flatten().map(|pick| pick.1).collect();
                reason = match chosen.as_slice() {
                    [_] if rules.iter().all(|rule| *rule == rules[0]) => rules[0],
                    // 애플리케이션마다 다른 규칙으로 같은 pod를 고르면 규칙을 하나로 말할 수 없다.
                    [_] => ChoiceReason::NotChosen,
                    _ => ChoiceReason::Application,
                };
            }
        }
        Dependency {
            candidates,
            chosen,
            chosen_in,
            state,
            reason,
            ..dependency.clone()
        }
    }

    /// The only candidate, else the only `@Primary`, else the one named like the parameter.
    fn pick(
        pods: &[PodInfo],
        parameter: &str,
        candidates: &[usize],
    ) -> Option<(usize, ChoiceReason)> {
        if let [only] = candidates {
            return Some((*only, ChoiceReason::OnlyCandidate));
        }
        let primary: Vec<usize> = candidates
            .iter()
            .copied()
            .filter(|c| pods[*c].primary)
            .collect();
        if !primary.is_empty() {
            return (primary.len() == 1).then(|| (primary[0], ChoiceReason::Primary));
        }
        let named: Vec<usize> = candidates
            .iter()
            .copied()
            .filter(|c| pods[*c].pod_name == parameter)
            .collect();
        (named.len() == 1).then(|| (named[0], ChoiceReason::Name))
    }

    /// Return the parameters the pod is injected into, as (pod index, dependency index).
    pub fn injections(&self, pod: usize) -> Vec<(usize, usize)> {
        let mut found = Vec::new();
        for (user, info) in self.pods.iter().enumerate() {
            for (index, dependency) in info.dependencies.iter().enumerate() {
                if dependency.chosen.contains(&pod) {
                    found.push((user, index));
                }
            }
        }
        found
    }

    /// Return every loop of pods that are injected into one another.
    pub fn cycles(&self) -> Vec<Vec<usize>> {
        let mut found = Vec::new();
        for start in 0..self.pods.len() {
            self.walk(&mut vec![start], &mut found);
        }
        found
    }

    fn walk(&self, path: &mut Vec<usize>, found: &mut Vec<Vec<usize>>) {
        let last = path[path.len() - 1];
        for dependency in &self.pods[last].dependencies {
            for chosen in &dependency.chosen {
                if *chosen == path[0] {
                    found.push(path.clone());
                } else if *chosen > path[0] && !path.contains(chosen) {
                    path.push(*chosen);
                    self.walk(path, found);
                    path.pop();
                }
            }
        }
    }

    /// Whether one container makes every injection of the loop.
    ///
    /// A parameter of a pod several applications hold has one chosen pod per
    /// application, so a loop can run through injections that no single
    /// container makes.
    fn in_one_container(&self, cycle: &[usize]) -> bool {
        let steps: Vec<Vec<&Option<String>>> = cycle
            .iter()
            .enumerate()
            .map(|(position, pod)| {
                let following = cycle[(position + 1) % cycle.len()];
                self.pods[*pod]
                    .dependencies
                    .iter()
                    .flat_map(|dependency| &dependency.chosen_in)
                    .filter(|(chosen, _)| *chosen == following)
                    .map(|(_, application)| application)
                    .collect()
            })
            .collect();
        let whole = |step: &Vec<&Option<String>>| step.iter().any(|scope| scope.is_none());
        let applications: BTreeSet<&String> =
            steps.iter().flatten().filter_map(|s| s.as_ref()).collect();
        steps.iter().all(whole)
            || applications.iter().any(|application| {
                steps.iter().all(|step| {
                    whole(step) || step.iter().any(|s| s.as_ref() == Some(*application))
                })
            })
    }

    /// Return the injections the container would refuse, each on its parameter.
    pub fn findings(&self) -> Vec<Finding> {
        let mut found = Vec::new();
        for pod in &self.pods {
            // 테스트는 필요한 pod만 골라 컨테이너에 넣으므로, 작업 폴더 전체를
            // 한 컨테이너로 본 모호함·누락 판정은 테스트 코드에서 맞지 않는다.
            if pod.place.is_test_code() {
                continue;
            }
            for dependency in &pod.dependencies {
                let names: Vec<&str> = dependency
                    .candidates
                    .iter()
                    .map(|c| self.pods[*c].name.as_str())
                    .collect();
                if dependency.state == DependencyState::Ambiguous {
                    found.push(Finding {
                        place: dependency.place.clone(),
                        column: dependency.column + 1,
                        severity: Severity::Error,
                        code: AMBIGUOUS_INJECTION,
                        arguments: arguments([
                            ("type", json!(dependency.type_name)),
                            ("candidates", json!(names)),
                        ]),
                        message: self.language.ambiguous_injection(
                            dependency.candidates.len(),
                            &dependency.type_name,
                            &names.join(", "),
                        ),
                        related: dependency
                            .candidates
                            .iter()
                            .map(|candidate| Related {
                                place: self.pods[*candidate].place.clone(),
                                message: self.language.candidate(&self.pods[*candidate].name),
                            })
                            .collect(),
                        parameter: Some((pod.identifier.clone(), dependency.name.clone())),
                    });
                }
                if dependency.state == DependencyState::Missing {
                    found.push(Finding {
                        place: dependency.place.clone(),
                        column: dependency.column + 1,
                        severity: Severity::Warning,
                        code: MISSING_POD,
                        arguments: arguments([("type", json!(dependency.type_name))]),
                        message: self.language.missing_pod(&dependency.type_name),
                        related: Vec::new(),
                        parameter: None,
                    });
                }
            }
        }
        for cycle in self.cycles() {
            if cycle.iter().any(|p| self.pods[*p].place.is_test_code()) {
                continue;
            }
            // 한 인자가 애플리케이션마다 다른 pod를 받으면 서로 다른 컨테이너의 pod가
            // 이어져 보인다. 순환의 모든 주입을 하는 컨테이너가 없으면 순환이 아니다.
            if !self.in_one_container(&cycle) {
                continue;
            }
            let mut names: Vec<&str> = cycle.iter().map(|p| self.pods[*p].name.as_str()).collect();
            names.push(self.pods[cycle[0]].name.as_str());
            let message = self.language.pod_cycle(&names.join(" -> "));
            let mut members = Vec::new();
            let mut columns = Vec::new();
            for (position, pod) in cycle.iter().enumerate() {
                let following = cycle[(position + 1) % cycle.len()];
                for dependency in &self.pods[*pod].dependencies {
                    if dependency.chosen.contains(&following) {
                        members.push(Related {
                            place: dependency.place.clone(),
                            message: self
                                .language
                                .injected_here(&self.pods[following].name, &self.pods[*pod].name),
                        });
                        columns.push(dependency.column + 1);
                    }
                }
            }
            for (member, column) in members.iter().zip(columns) {
                found.push(Finding {
                    place: member.place.clone(),
                    column,
                    severity: Severity::Error,
                    code: POD_CYCLE,
                    arguments: arguments([("chain", json!(names))]),
                    message: message.clone(),
                    related: members
                        .iter()
                        .filter(|other| *other != member)
                        .cloned()
                        .collect(),
                    parameter: None,
                });
            }
        }
        found
    }

    /// Return where the pod at this position comes from or goes to.
    ///
    /// On a constructor parameter: the pods that can be injected into it. On
    /// the line that declares a pod: the parameters it is injected into.
    pub fn targets(&self, path: &str, line: u32, column: u32) -> BTreeSet<Place> {
        let mut found = BTreeSet::new();
        for (index, pod) in self.pods.iter().enumerate() {
            let on_line: Vec<&Dependency> = pod
                .dependencies
                .iter()
                .filter(|d| d.place.path == path && d.place.line == line)
                .collect();
            let mut under_cursor: Vec<&Dependency> = on_line
                .iter()
                .copied()
                .filter(|d| d.column <= column && column <= d.end_column)
                .collect();
            if under_cursor.is_empty() {
                under_cursor = on_line;
            }
            for dependency in under_cursor {
                found.extend(
                    dependency
                        .candidates
                        .iter()
                        .map(|c| self.pods[*c].place.clone()),
                );
            }
            if pod.place.path == path && pod.place.line == line {
                found.extend(
                    self.injections(index)
                        .into_iter()
                        .map(|(user, at)| self.pods[user].dependencies[at].place.clone()),
                );
            }
        }
        found
    }

    /// Return the lines of text to show above the pods of a file, and above
    /// their constructor parameters when `parameters` is true.
    pub fn lenses(&self, path: &str, parameters: bool) -> Vec<Lens> {
        let mut found = Vec::new();
        for (index, pod) in self.pods.iter().enumerate() {
            if pod.place.path != path {
                continue;
            }
            let injected: Vec<Place> = self
                .injections(index)
                .into_iter()
                .map(|(user, at)| self.pods[user].dependencies[at].place.clone())
                .collect();
            // A pod nothing receives (a handler, a use case) gets no line: a zero says nothing.
            if !injected.is_empty() {
                found.push(Lens {
                    place: pod.place.clone(),
                    title: self.language.injected_into(injected.len()),
                    targets: injected,
                    action: LensAction::ShowTargets,
                });
            }
            for dependency in pod.dependencies.iter().filter(|_| parameters) {
                found.push(Lens {
                    place: dependency.place.clone(),
                    title: format!("{} ← {}", dependency.name, self.summary(dependency)),
                    targets: dependency
                        .candidates
                        .iter()
                        .map(|c| self.pods[*c].place.clone())
                        .collect(),
                    action: LensAction::ShowTargets,
                });
            }
        }
        found
    }

    /// Return what to write after each constructor parameter of a file: the pod it receives.
    ///
    /// A parameter whose type comes from outside the workspace gets none; its pod is not here.
    /// A constructor a pod inherits is written in its base class's file, so its hints
    /// belong to that file, once, however many pods inherit it.
    pub fn hints(&self, path: &str) -> Vec<Hint> {
        let mut found: Vec<Hint> = Vec::new();
        for dependency in self.pods.iter().flat_map(|pod| &pod.dependencies) {
            if dependency.place.path != path || dependency.state == DependencyState::External {
                continue;
            }
            let single = match dependency.chosen.as_slice() {
                [chosen] if dependency.state == DependencyState::Resolved => Some(*chosen),
                _ => None,
            };
            let hint = Hint {
                place: Place {
                    path: dependency.place.path.clone(),
                    line: dependency.end.0,
                },
                column: dependency.end.1,
                label: format!("← {}", self.summary(dependency)),
                target: single.map(|chosen| self.pods[chosen].place.clone()),
                tooltip: self.explained(dependency),
            };
            if !found.contains(&hint) {
                found.push(hint);
            }
        }
        found
    }

    fn summary(&self, dependency: &Dependency) -> String {
        match dependency.state {
            DependencyState::Resolved => match dependency.chosen.as_slice() {
                [chosen] => self.pods[*chosen].name.clone(),
                chosen => self.language.one_per_application(chosen.len()),
            },
            DependencyState::Collection => self
                .language
                .all_pods_of(dependency.chosen.len(), &dependency.type_name),
            DependencyState::Qualified => self
                .language
                .chosen_by_qualifier(dependency.candidates.len()),
            DependencyState::Ambiguous => self.language.none_chosen(dependency.candidates.len()),
            DependencyState::Missing => self.language.no_pod(),
            DependencyState::External => self.language.provided_outside(&dependency.type_name),
        }
    }

    /// Explain the pod or parameter at this position, as Markdown.
    ///
    /// On a constructor parameter: which pod is injected and why. On the line
    /// that declares a pod: what it is and where it is injected. None when the
    /// line holds neither.
    pub fn hover(&self, path: &str, line: u32, column: u32) -> Option<String> {
        self.hover_live(path, line, column, None)
    }

    /// `hover`, with what the running application reports after each part when `live` is given.
    pub fn hover_live(
        &self,
        path: &str,
        line: u32,
        column: u32,
        live: Option<&LivePods>,
    ) -> Option<String> {
        let on_line: Vec<(usize, &Dependency)> = self
            .pods
            .iter()
            .enumerate()
            .flat_map(|(owner, pod)| pod.dependencies.iter().map(move |d| (owner, d)))
            .filter(|(_, d)| d.place.path == path && d.place.line == line)
            .collect();
        let mut sections: Vec<String> = on_line
            .iter()
            .filter(|(_, d)| d.column <= column && column <= d.end_column)
            .map(|(owner, d)| self.explained_live(*owner, d, live))
            .collect();
        if sections.is_empty() {
            sections = self
                .pods
                .iter()
                .enumerate()
                .filter(|(_, pod)| pod.place.path == path && pod.place.line == line)
                .map(|(index, _)| self.described_live(index, live))
                .collect();
        }
        if sections.is_empty() {
            sections = on_line
                .iter()
                .map(|(owner, d)| self.explained_live(*owner, d, live))
                .collect();
        }
        (!sections.is_empty()).then(|| sections.join(RULE))
    }

    fn explained_live(
        &self,
        owner: usize,
        dependency: &Dependency,
        live: Option<&LivePods>,
    ) -> String {
        let mut text = self.explained(dependency);
        if let Some(live) = live {
            let language = self.language;
            let owner_pod = &self.pods[owner];
            let verdict = match live.declared_by(&owner_pod.identifier) {
                None => language.live_pod_missing(&format!("`{}`", owner_pod.name)),
                Some(found) if !found.instantiated => {
                    language.live_owner_not_created(&format!("**{}**", owner_pod.name))
                }
                Some(found) => match found
                    .dependencies
                    .iter()
                    .find(|received| received.parameter == dependency.name)
                {
                    None => language.live_parameter_missing(&dependency.name),
                    Some(received) if received.pods.is_empty() => {
                        language.live_parameter_received_nothing()
                    }
                    Some(received) => {
                        let pods: Vec<String> = received
                            .pods
                            .iter()
                            .map(|name| self.live_located(live, name))
                            .collect();
                        language.live_parameter_received(&pods.join(", "))
                    }
                },
            };
            let _ = write!(
                text,
                "{PARAGRAPH}{}{PARAGRAPH}{verdict}",
                language.live_heading()
            );
        }
        text
    }

    fn described_live(&self, index: usize, live: Option<&LivePods>) -> String {
        let mut text = self.described(index);
        if let Some(live) = live {
            let language = self.language;
            let pod = &self.pods[index];
            let _ = write!(text, "{PARAGRAPH}{}{PARAGRAPH}", language.live_heading());
            match live.declared_by(&pod.identifier) {
                None => text.push_str(&language.live_pod_missing(&format!("`{}`", pod.name))),
                Some(found) => self.write_live_pod(&mut text, live, found),
            }
        }
        text
    }

    /// Say in Markdown whether the running application created a pod, how long it took, and what it received.
    fn write_live_pod(&self, text: &mut String, live: &LivePods, found: &LivePod) {
        let language = self.language;
        let Some(seconds) = found.elapsed_seconds.filter(|_| found.instantiated) else {
            text.push_str(&language.live_not_created());
            return;
        };
        text.push_str(&language.live_created(&milliseconds(seconds), found.instantiation_count));
        if found.dependencies.is_empty() {
            return;
        }
        text.push_str(PARAGRAPH);
        text.push_str(language.live_received());
        for received in &found.dependencies {
            let pods: Vec<String> = received
                .pods
                .iter()
                .map(|name| self.live_located(live, name))
                .collect();
            let pods = if pods.is_empty() {
                language.live_nothing().to_owned()
            } else {
                pods.join(", ")
            };
            // Writing to a String cannot fail.
            let _ = write!(text, "\n- `{}` ← {pods}", received.parameter);
        }
    }

    /// The pod a running application names, as Markdown: linked to its declaration when the source has it.
    fn live_located(&self, live: &LivePods, name: &str) -> String {
        live.named(name)
            .and_then(|found| {
                self.pods
                    .iter()
                    .position(|pod| same_name(&pod.identifier, &found.module, &found.qualname))
            })
            .map_or_else(|| format!("`{name}`"), |index| self.located(index))
    }

    /// Say in Markdown which pod a parameter receives and which rule decided it.
    fn explained(&self, dependency: &Dependency) -> String {
        let requested = format!("`{}`", dependency.type_name);
        let count = dependency.candidates.len();
        let chosen: Vec<String> = dependency.chosen.iter().map(|c| self.located(*c)).collect();
        let chosen = chosen.join(", ");
        let language = self.language;
        let verdict = match dependency.state {
            DependencyState::Resolved => match dependency.reason {
                ChoiceReason::OnlyCandidate => language.injects_only_candidate(&chosen, &requested),
                ChoiceReason::Primary => language.injects_primary(&chosen, &requested, count),
                ChoiceReason::Name => {
                    language.injects_by_name(&chosen, &requested, count, &dependency.name)
                }
                ChoiceReason::NotChosen => language.injects(&chosen),
                ChoiceReason::Application => language.injects_by_application(&chosen, &requested),
            },
            DependencyState::Collection => language.injects_collection(&requested, count),
            DependencyState::Qualified => language.qualifier_chooses(&requested, count),
            DependencyState::Ambiguous => language.ambiguous_explained(&requested, count),
            DependencyState::Missing => language.missing_explained(&requested),
            DependencyState::External => language.external_explained(&requested),
        };
        let mut text = format!("**{}**: {requested}{PARAGRAPH}{verdict}", dependency.name);
        if count > 1 {
            text.push_str(PARAGRAPH);
            text.push_str(self.language.candidates());
            for candidate in &dependency.candidates {
                // Writing to a String cannot fail.
                let _ = write!(text, "\n- {}", self.located(*candidate));
            }
        }
        text
    }

    /// Say in Markdown what a pod is and where it is injected.
    fn described(&self, index: usize) -> String {
        let pod = &self.pods[index];
        let injections = self.injections(index);
        let mut provided: Vec<&str> = pod
            .provides
            .iter()
            .map(|name| name.rsplit('.').next().unwrap_or(name))
            .collect();
        provided.sort();
        let provided: Vec<String> = provided.iter().map(|name| format!("`{name}`")).collect();
        let mut text = [
            self.language
                .pod_heading(&pod.name, &pod.stereotype, pod.primary),
            self.language.provides(&provided.join(", ")),
            self.language.injected_into_places(injections.len()),
        ]
        .join(PARAGRAPH);
        for (user, at) in injections {
            let dependency = &self.pods[user].dependencies[at];
            // Writing to a String cannot fail.
            let _ = write!(
                text,
                "\n- {}({}) — `{}:{}`",
                self.pods[user].name, dependency.name, dependency.place.path, dependency.place.line
            );
        }
        text
    }

    fn located(&self, index: usize) -> String {
        let pod = &self.pods[index];
        format!(
            "**{}** (`{}:{}`{})",
            pod.name,
            pod.place.path,
            pod.place.line,
            if pod.primary { ", primary" } else { "" }
        )
    }

    /// Return the pods whose name contains `query`, ignoring case; all of them for an empty query.
    pub fn symbols(&self, query: &str) -> Vec<&PodInfo> {
        let wanted = query.to_lowercase();
        self.pods
            .iter()
            .filter(|pod| pod.name.to_lowercase().contains(&wanted))
            .collect()
    }

    /// Return the pods that would settle an ambiguous parameter if marked `@Primary`.
    ///
    /// Empty when the parameter is not ambiguous, when a candidate is already
    /// primary (a second `@Primary` would not help), and for candidates
    /// declared as functions, which `Primary` does not accept.
    pub fn primary_fixes(&self, identifier: &str, parameter: &str) -> Vec<&PodInfo> {
        self.pods
            .iter()
            .filter(|pod| pod.identifier == identifier)
            .flat_map(|pod| &pod.dependencies)
            .filter(|dependency| {
                dependency.name == parameter
                    && dependency.state == DependencyState::Ambiguous
                    && !dependency.candidates.iter().any(|c| self.pods[*c].primary)
            })
            .flat_map(|dependency| dependency.candidates.iter().map(|c| &self.pods[*c]))
            .filter(|pod| pod.kind == PodKind::Class)
            .collect()
    }

    /// Return every pod with what it needs and where it is used.
    pub fn tree(&self) -> Value {
        let mut injected: Vec<Vec<Value>> = vec![Vec::new(); self.pods.len()];
        for user in &self.pods {
            for dependency in &user.dependencies {
                for chosen in &dependency.chosen {
                    injected[*chosen].push(json!({
                        "id": user.identifier,
                        "name": user.name,
                        "parameter": dependency.name,
                        "place": dependency.place,
                    }));
                }
            }
        }
        let pods: Vec<Value> = self
            .pods
            .iter()
            .zip(injected)
            .map(|(pod, injected)| {
                let dependencies: Vec<Value> = pod
                    .dependencies
                    .iter()
                    .map(|dependency| {
                        let shown = if dependency.chosen.is_empty() {
                            &dependency.candidates
                        } else {
                            &dependency.chosen
                        };
                        let pods: Vec<Value> = shown
                            .iter()
                            .map(|index| {
                                let pod = &self.pods[*index];
                                json!({"id": pod.identifier, "name": pod.name, "place": pod.place})
                            })
                            .collect();
                        json!({
                            "name": dependency.name,
                            "type": dependency.type_name,
                            "state": dependency.state,
                            "place": dependency.place,
                            "pods": pods,
                        })
                    })
                    .collect();
                json!({
                    "id": pod.identifier,
                    "name": pod.name,
                    "stereotype": pod.stereotype,
                    "service": pod.service,
                    "primary": pod.primary,
                    "test": pod.place.is_test_code(),
                    "place": pod.place,
                    "dependencies": dependencies,
                    "injectedInto": injected,
                })
            })
            .collect();
        Value::Array(pods)
    }
}

/// Reads pod declarations and constructor parameters from source.
struct Declarations<'t, 'a> {
    table: &'t SymbolTable<'a>,
}

impl<'t, 'a> Declarations<'t, 'a> {
    /// Return every pod with its parameters still unresolved.
    fn declared(&self) -> Vec<PodInfo> {
        let mut pods = Vec::new();
        for symbol in &self.table.classes {
            let module = &self.table.modules[symbol.module];
            let Some(decorator) = self.pod_decorator(symbol.module, &symbol.node.decorator_list)
            else {
                continue;
            };
            let dependencies = match self.constructor(symbol, &mut Vec::new()) {
                Some((owner, parameters)) => self.parameters(owner, parameters, RECEIVER),
                None => Vec::new(),
            };
            pods.push(PodInfo {
                identifier: symbol.qualname.clone(),
                name: symbol.name.to_owned(),
                kind: PodKind::Class,
                stereotype: Self::written(module, decorator),
                service: module.service.clone(),
                place: Place {
                    path: module.path.clone(),
                    line: module.line(symbol.node.name.start()),
                },
                primary: self.is_primary(symbol.module, &symbol.node.decorator_list),
                pod_name: Self::pod_name(decorator),
                provides: self.ancestry(&symbol.qualname),
                dependencies,
                mark_primary: Self::mark_primary(module, &symbol.node.decorator_list),
            });
        }
        for (index, module) in self.table.modules.iter().enumerate() {
            for statement in &module.ast.body {
                let Stmt::FunctionDef(node) = statement else {
                    continue;
                };
                let (Some(decorator), Some(returns)) = (
                    self.pod_decorator(index, &node.decorator_list),
                    &node.returns,
                ) else {
                    continue;
                };
                let provides = match self.table.resolve_expression(index, returns) {
                    Some(returned) => self.ancestry(&returned),
                    None => BTreeSet::new(),
                };
                pods.push(PodInfo {
                    identifier: format!("{}.{}", module.name, node.name.as_str()),
                    name: node.name.as_str().to_owned(),
                    kind: PodKind::Function,
                    stereotype: Self::written(module, decorator),
                    service: module.service.clone(),
                    place: Place {
                        path: module.path.clone(),
                        line: module.line(node.name.start()),
                    },
                    primary: self.is_primary(index, &node.decorator_list),
                    pod_name: Self::pod_name(decorator),
                    provides,
                    dependencies: self.parameters(index, &node.parameters, 0),
                    mark_primary: Self::mark_primary(module, &node.decorator_list),
                });
            }
        }
        pods
    }

    fn pod_decorator<'d>(
        &self,
        module: usize,
        decorators: &'d [Decorator],
    ) -> Option<&'d Decorator> {
        decorators
            .iter()
            .find(|decorator| self.registers_pod(module, decorator))
    }

    /// True for the framework's stereotypes and for a workspace class deriving from one.
    fn registers_pod(&self, module: usize, decorator: &Decorator) -> bool {
        match self.table.resolve_expression(module, &decorator.expression) {
            Some(resolved) => self
                .ancestry(&resolved)
                .iter()
                .any(|name| POD_DECORATORS.contains(&Self::key(name).as_str())),
            None => false,
        }
    }

    /// Build the edits that mark what `decorators` decorate as primary.
    fn mark_primary(module: &Module, decorators: &[Decorator]) -> Vec<Insertion> {
        let mut after_imports = 0;
        let mut imported: Option<&str> = None;
        for statement in &module.ast.body {
            match statement {
                Stmt::Import(_) => {}
                Stmt::ImportFrom(node) => {
                    let alias = node
                        .names
                        .iter()
                        .find(|alias| alias.name.as_str() == PRIMARY_CLASS);
                    if let (None, Some(alias)) = (imported, alias) {
                        imported = Some(alias.asname.as_ref().unwrap_or(&alias.name).as_str());
                    }
                }
                _ => continue,
            }
            after_imports = after_imports.max(module.line(statement.end()));
        }
        let mut edits = Vec::new();
        if imported.is_none() {
            edits.push(Insertion {
                place: Place {
                    path: module.path.clone(),
                    line: after_imports + 1,
                },
                text: PRIMARY_IMPORT.to_owned(),
            });
        }
        let first = decorators
            .iter()
            .map(|d| module.line(d.start()))
            .min()
            .unwrap_or(1);
        edits.push(Insertion {
            place: Place {
                path: module.path.clone(),
                line: first,
            },
            text: format!("@{}()\n", imported.unwrap_or(PRIMARY_CLASS)),
        });
        edits
    }

    fn is_primary(&self, module: usize, decorators: &[Decorator]) -> bool {
        decorators.iter().any(|decorator| {
            self.table
                .resolve_expression(module, &decorator.expression)
                .is_some_and(|resolved| Self::key(&resolved) == PRIMARY_DECORATOR)
        })
    }

    /// Return the last segment of a name, lower-cased with underscores removed.
    fn key(name: &str) -> String {
        name.rsplit('.')
            .next()
            .unwrap_or(name)
            .replace('_', "")
            .to_lowercase()
    }

    fn written(module: &Module, decorator: &Decorator) -> String {
        let target = match &decorator.expression {
            Expr::Call(call) => call.func.as_ref(),
            other => other,
        };
        module.text_of(target.range()).to_owned()
    }

    fn pod_name(decorator: &Decorator) -> String {
        let Expr::Call(call) = &decorator.expression else {
            return String::new();
        };
        for keyword in &call.arguments.keywords {
            let named = keyword
                .arg
                .as_ref()
                .is_some_and(|arg| arg.as_str() == NAME_KEYWORD);
            if let (true, Expr::StringLiteral(literal)) = (named, &keyword.value) {
                return literal.value.to_str().to_owned();
            }
        }
        String::new()
    }

    /// Return the type and every base it derives from, inside or outside the workspace.
    fn ancestry(&self, qualname: &str) -> BTreeSet<String> {
        let mut found = BTreeSet::new();
        self.collect_ancestry(qualname, &mut Vec::new(), &mut found);
        found
    }

    fn collect_ancestry(
        &self,
        qualname: &str,
        seen: &mut Vec<String>,
        found: &mut BTreeSet<String>,
    ) {
        found.insert(qualname.to_owned());
        let Some(symbol) = self.table.class(qualname) else {
            return;
        };
        if seen.iter().any(|name| name == qualname) {
            return;
        }
        seen.push(qualname.to_owned());
        for base in Self::bases(symbol) {
            if let Some(resolved) = self.table.resolve_expression(symbol.module, base) {
                self.collect_ancestry(&resolved, seen, found);
            }
        }
        seen.pop();
    }

    fn bases<'s>(symbol: &'s ClassSymbol<'a>) -> &'s [Expr] {
        match &symbol.node.arguments {
            Some(arguments) => &arguments.args,
            None => &[],
        }
    }

    /// Find the `__init__` the class runs: its own, or the nearest base's.
    fn constructor(
        &self,
        symbol: &ClassSymbol<'a>,
        seen: &mut Vec<String>,
    ) -> Option<(usize, &'a Parameters)> {
        if let Some(own) = symbol.methods.get(CONSTRUCTOR) {
            return Some((symbol.module, &own.parameters));
        }
        seen.push(symbol.qualname.clone());
        let mut inherited = None;
        for base in Self::bases(symbol) {
            let parent = self
                .table
                .resolve_expression(symbol.module, base)
                .and_then(|resolved| self.table.class(&resolved));
            let Some(parent) = parent else {
                continue;
            };
            if seen.contains(&parent.qualname) {
                continue;
            }
            inherited = self.constructor(parent, seen);
            if inherited.is_some() {
                break;
            }
        }
        seen.pop();
        inherited
    }

    fn parameters(
        &self,
        module: usize,
        parameters: &Parameters,
        skipped: usize,
    ) -> Vec<Dependency> {
        let owner = &self.table.modules[module];
        parameters
            .args
            .iter()
            .skip(skipped)
            .chain(&parameters.kwonlyargs)
            .filter_map(|argument| {
                let parameter = &argument.parameter;
                let annotation = parameter.annotation.as_ref()?;
                let request = self.request(module, &owner.text, annotation);
                Some(Dependency {
                    name: parameter.name.as_str().to_owned(),
                    type_name: request.type_name,
                    place: Place {
                        path: owner.path.clone(),
                        line: owner.line(parameter.start()),
                    },
                    column: owner.column(parameter.start()),
                    end_column: owner.column(parameter.end()),
                    end: (
                        owner.line(parameter.end()),
                        owner.utf16_column(parameter.end()),
                    ),
                    requested: request.requested,
                    candidates: Vec::new(),
                    chosen: Vec::new(),
                    chosen_in: Vec::new(),
                    state: if request.collection {
                        DependencyState::Collection
                    } else if request.qualified {
                        DependencyState::Qualified
                    } else if request.optional {
                        DependencyState::External
                    } else {
                        DependencyState::Resolved
                    },
                    reason: ChoiceReason::NotChosen,
                })
            })
            .collect()
    }

    /// Strip `Annotated[...]`, `| None`, `Optional[...]`, and collection wrappers.
    ///
    /// `text` is the source the annotation's ranges point into: the module, or
    /// the contents of a string annotation.
    fn request(&self, module: usize, text: &str, annotation: &Expr) -> Request {
        let mut request = Request {
            type_name: String::new(),
            requested: String::new(),
            optional: false,
            collection: false,
            qualified: false,
        };
        let mut target = annotation;
        loop {
            match target {
                Expr::StringLiteral(literal) => {
                    let inner = literal.value.to_str();
                    if let Ok(parsed) = parse_expression(inner) {
                        let nested = self.request(module, inner, parsed.expr());
                        return Request {
                            optional: request.optional || nested.optional,
                            collection: request.collection || nested.collection,
                            qualified: request.qualified || nested.qualified,
                            ..nested
                        };
                    }
                    break;
                }
                Expr::BinOp(binary) if binary.op == Operator::BitOr => {
                    request.optional = true;
                    target = if matches!(binary.left.as_ref(), Expr::NoneLiteral(_)) {
                        &binary.right
                    } else {
                        &binary.left
                    };
                }
                Expr::Subscript(subscript) => {
                    let wrapper = &text[subscript.value.range()];
                    let name = wrapper.rsplit('.').next().unwrap_or(wrapper);
                    let elements: &[Expr] = match subscript.slice.as_ref() {
                        Expr::Tuple(tuple) => &tuple.elts,
                        single => std::slice::from_ref(single),
                    };
                    let (Some(first), Some(last)) = (elements.first(), elements.last()) else {
                        break;
                    };
                    if name == ANNOTATED {
                        request.qualified = request.qualified
                            || elements[1..].iter().any(|extra| match extra {
                                Expr::Call(call) => text[call.func.range()].ends_with(QUALIFIER),
                                _ => false,
                            });
                        target = first;
                    } else if name == OPTIONAL {
                        request.optional = true;
                        target = first;
                    } else if SINGLE_ELEMENT_COLLECTIONS.contains(&name) {
                        request.collection = true;
                        target = first;
                    } else if KEYED_COLLECTIONS.contains(&name) {
                        request.collection = true;
                        target = last;
                    } else {
                        break;
                    }
                }
                _ => break,
            }
        }
        request.type_name = text[target.range()].to_owned();
        request.requested = self
            .table
            .resolve_expression(module, target)
            .unwrap_or_default();
        request
    }
}
