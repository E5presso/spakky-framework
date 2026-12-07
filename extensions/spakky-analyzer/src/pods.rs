//! Stage 3: the pods of a project and which pod each constructor parameter receives.

use std::collections::{BTreeSet, HashMap};

use ruff_python_ast::{Decorator, Expr, Operator, Parameters, Stmt};
use ruff_python_parser::parse_expression;
use ruff_text_size::Ranged;
use serde::Serialize;
use serde_json::{Value, json};

use crate::source::Module;
use crate::symbols::{ClassSymbol, SymbolTable};

/// Decorators that register a pod, lower-cased with underscores removed.
const POD_DECORATORS: [&str; 14] = [
    "pod",
    "controller",
    "usecase",
    "configuration",
    "repository",
    "eventhandler",
    "taskhandler",
    "aspect",
    "asyncaspect",
    "saga",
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

/// A line of a file, relative to the analyzed root.
#[derive(Clone, Debug, PartialEq, Eq, PartialOrd, Ord, Hash, Serialize)]
pub struct Place {
    pub path: String,
    /// 1-based line number.
    pub line: u32,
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
    /// Qualified name of the requested type; empty when it is not a name.
    requested: String,
    /// Indexes of the pods that provide the requested type.
    pub candidates: Vec<usize>,
    /// Indexes of the pods injected: one when resolved, all for a collection.
    pub chosen: Vec<usize>,
    pub state: DependencyState,
}

/// One class or function registered as a pod.
#[derive(Clone, Debug)]
pub struct PodInfo {
    /// Qualified name of the class or function.
    pub identifier: String,
    pub name: String,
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
}

/// How serious a finding is.
#[derive(Clone, Copy, Debug, Serialize)]
#[serde(rename_all = "lowercase")]
pub enum Severity {
    Error,
    Warning,
}

/// A problem on a line.
#[derive(Clone, Debug, Serialize)]
pub struct Finding {
    pub place: Place,
    pub severity: Severity,
    pub message: String,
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
}

impl PodGraph {
    /// Find the pods of the modules and resolve what each one is given.
    pub fn analyze(table: &SymbolTable<'_>) -> Self {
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
                    .map(|dependency| Self::resolved(table, &pods, &providers, dependency))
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
                    {
                        *index = position[*index];
                    }
                }
                pod
            })
            .collect();
        Self { pods }
    }

    /// Choose among the pods that provide the requested type, as the container does.
    fn resolved(
        table: &SymbolTable<'_>,
        pods: &[PodInfo],
        providers: &HashMap<&str, Vec<usize>>,
        dependency: &Dependency,
    ) -> Dependency {
        let candidates = providers
            .get(dependency.requested.as_str())
            .cloned()
            .unwrap_or_default();
        let mut chosen = Vec::new();
        let mut state = dependency.state;
        if state == DependencyState::Collection {
            chosen = candidates.clone();
        } else if candidates.is_empty() {
            let optional = state == DependencyState::External;
            let declared_here = table.class(&dependency.requested).is_some();
            state = if declared_here && !optional {
                DependencyState::Missing
            } else {
                DependencyState::External
            };
        } else if state != DependencyState::Qualified {
            state = DependencyState::Ambiguous;
            if let Some(picked) = Self::pick(pods, &dependency.name, &candidates) {
                chosen = vec![picked];
                state = DependencyState::Resolved;
            }
        }
        Dependency {
            candidates,
            chosen,
            state,
            ..dependency.clone()
        }
    }

    /// The only candidate, else the only `@Primary`, else the one named like the parameter.
    fn pick(pods: &[PodInfo], parameter: &str, candidates: &[usize]) -> Option<usize> {
        if let [only] = candidates {
            return Some(*only);
        }
        let primary: Vec<usize> = candidates
            .iter()
            .copied()
            .filter(|c| pods[*c].primary)
            .collect();
        if !primary.is_empty() {
            return (primary.len() == 1).then(|| primary[0]);
        }
        let named: Vec<usize> = candidates
            .iter()
            .copied()
            .filter(|c| pods[*c].pod_name == parameter)
            .collect();
        (named.len() == 1).then(|| named[0])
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

    /// Return the injections the container would refuse, each on its parameter.
    pub fn findings(&self) -> Vec<Finding> {
        let mut found = Vec::new();
        for pod in &self.pods {
            for dependency in &pod.dependencies {
                let names: Vec<&str> = dependency
                    .candidates
                    .iter()
                    .map(|c| self.pods[*c].name.as_str())
                    .collect();
                if dependency.state == DependencyState::Ambiguous {
                    found.push(Finding {
                        place: dependency.place.clone(),
                        severity: Severity::Error,
                        message: format!(
                            "{} pods provide {} ({}). Mark one with @Primary, or select one with a Qualifier.",
                            dependency.candidates.len(),
                            dependency.type_name,
                            names.join(", ")
                        ),
                    });
                }
                if dependency.state == DependencyState::Missing {
                    found.push(Finding {
                        place: dependency.place.clone(),
                        severity: Severity::Warning,
                        message: format!(
                            "No pod in this workspace provides {}.",
                            dependency.type_name
                        ),
                    });
                }
            }
        }
        for cycle in self.cycles() {
            let mut names: Vec<&str> = cycle.iter().map(|p| self.pods[*p].name.as_str()).collect();
            names.push(self.pods[cycle[0]].name.as_str());
            let message = format!("Pod dependency cycle: {}.", names.join(" -> "));
            for (position, pod) in cycle.iter().enumerate() {
                let following = cycle[(position + 1) % cycle.len()];
                for dependency in &self.pods[*pod].dependencies {
                    if dependency.chosen.contains(&following) {
                        found.push(Finding {
                            place: dependency.place.clone(),
                            severity: Severity::Error,
                            message: message.clone(),
                        });
                    }
                }
            }
        }
        found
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
                    requested: request.requested,
                    candidates: Vec::new(),
                    chosen: Vec::new(),
                    state: if request.collection {
                        DependencyState::Collection
                    } else if request.qualified {
                        DependencyState::Qualified
                    } else if request.optional {
                        DependencyState::External
                    } else {
                        DependencyState::Resolved
                    },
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
