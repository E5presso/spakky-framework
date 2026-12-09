//! Stages 3 to 5: types of expressions, calls followed from each starting
//! method, and the event flow they add up to.
//!
//! A value is a set of possible types because the analysis does not follow
//! control flow: `A() if flag else B()` is both `A` and `B`. An empty set means
//! the code does not say. A publish call counts when the type of its argument
//! is an event class; a call that hands something to a publisher without a
//! readable event type is reported as unresolved instead of guessed.

use std::cell::RefCell;
use std::collections::{BTreeMap, BTreeSet, HashMap, HashSet};
use std::rc::Rc;

use ruff_python_ast::visitor::{self, Visitor};
use ruff_python_ast::{
    Comprehension, Decorator, Expr, ExprCall, Operator, Stmt, StmtFunctionDef, WithItem,
};
use ruff_python_parser::parse_expression;
use ruff_text_size::Ranged;
use serde_json::{Map, Value, json};

use crate::places::{
    EVENT_CYCLE, Finding, Lens, LensAction, NO_FAULT_HANDLER, NO_RECEIVER, Place, Related,
    Severity, UNREADABLE_EMISSION, arguments,
};
use crate::symbols::{ClassSymbol, SymbolTable, dotted_name};
use crate::text::Language;

const SCHEMA_VERSION: u32 = 4;
const PUBLISHER_TYPES: [&str; 4] = [
    "IEventBus",
    "IAsyncEventBus",
    "IEventPublisher",
    "IAsyncEventPublisher",
];
const PUBLISH_METHODS: [&str; 2] = ["send", "publish"];
const AGGREGATE_EMIT_METHOD: &str = "add_event";
/// The property of an aggregate that holds the events `add_event` recorded.
const AGGREGATE_EVENTS: &str = "events";
/// The base class of an aggregate, whose `events` holds what `add_event` recorded.
const AGGREGATE_ROOT: &str = "AbstractAggregateRoot";
const HANDLER_DECORATORS: [&str; 2] = ["EventHandler", "event_handler"];
const USE_CASE_DECORATORS: [&str; 2] = ["UseCase", "use_case"];
/// Methods a use case is entered through: `execute` is what `spakky generate usecase` writes.
const USE_CASE_METHODS: [&str; 2] = ["run", "execute"];
/// Title of the lens that opens the event flow around a handler or use case.
const LENS_RANK_EMITTED: u8 = 0;
const LENS_RANK_RECEIVED: u8 = 1;
const LENS_RANK_UNDONE: u8 = 2;
const LENS_RANK_FLOW: u8 = 3;
/// Framework generic ports whose source is outside the analyzed tree.
const GENERIC_PORTS: [&str; 2] = ["IGenericRepository", "IAsyncGenericRepository"];
/// Methods of the generic ports that return their first type argument.
const GENERIC_RETURNS: [&str; 4] = ["get", "get_or_none", "save", "delete"];
/// Methods of the generic ports that return a sequence of their first type argument.
const GENERIC_ELEMENT_RETURNS: [&str; 3] = ["range", "save_all", "delete_all"];
/// Annotations whose value is the wrapped type as far as calls are concerned.
const TRANSPARENT_WRAPPERS: [&str; 7] = [
    "Awaitable",
    "Coroutine",
    "Optional",
    "Annotated",
    "Final",
    "ClassVar",
    "Required",
];
/// Annotations whose iteration yields their first type argument.
const ELEMENT_CONTAINERS: [&str; 12] = [
    "list",
    "set",
    "frozenset",
    "tuple",
    "Sequence",
    "Iterable",
    "Iterator",
    "Collection",
    "AsyncIterable",
    "AsyncIterator",
    "List",
    "Set",
];
const CONTAINER_TYPE: &str = "(container)";
const CONSTRUCTOR_METHODS: [&str; 2] = ["__init__", "__post_init__"];
const PROPERTY_DECORATORS: [&str; 2] = ["property", "cached_property"];
/// Assignments are read twice so a name bound late in a body is known to earlier uses.
const ENVIRONMENT_PASSES: usize = 2;
/// Column of a finding that is about its whole line.
const WHOLE_LINE: u32 = 1;

/// One possible type of an expression.
#[derive(Clone, Debug, PartialEq, Eq, PartialOrd, Ord, Hash)]
struct TypeValue {
    /// Qualified name of a project class, or the plain name of an outside one.
    name: String,
    /// The class object itself rather than an instance of it.
    is_class: bool,
    /// Generic arguments, in declaration order.
    arguments: Vec<TypeSet>,
}

impl TypeValue {
    fn of(name: String) -> Self {
        Self {
            name,
            is_class: false,
            arguments: Vec::new(),
        }
    }

    fn instance(&self) -> Self {
        Self {
            is_class: false,
            ..self.clone()
        }
    }
}

type TypeSet = BTreeSet<TypeValue>;
type Bindings = BTreeMap<String, TypeSet>;

/// A module-level function or a method.
#[derive(Clone)]
struct Function<'a> {
    qualname: String,
    module: usize,
    node: &'a StmtFunctionDef,
}

/// A body together with the class and generic bindings it is seen through.
#[derive(Clone)]
struct Definition<'a> {
    function: Function<'a>,
    owner: Option<TypeValue>,
    bindings: Bindings,
}

/// Where an expression is evaluated.
struct Scope {
    module: usize,
    owner: Option<TypeValue>,
    bindings: Bindings,
    variables: HashMap<String, TypeSet>,
}

/// A place in a body that gives a name or a `self` attribute a type.
enum Bind<'a> {
    Declared {
        name: &'a str,
        annotation: &'a Expr,
        value: Option<&'a Expr>,
    },
    Assigned {
        name: &'a str,
        value: &'a Expr,
    },
    Iterated {
        name: &'a str,
        iterable: &'a Expr,
    },
    SelfAssigned {
        attribute: &'a str,
        value: &'a Expr,
    },
    SelfDeclared {
        attribute: &'a str,
        annotation: &'a Expr,
    },
}

/// The bindings and calls of one function, nested functions included.
#[derive(Default)]
struct Body<'a> {
    binds: Vec<Bind<'a>>,
    calls: Vec<&'a ExprCall>,
}

impl<'a> Body<'a> {
    fn of(function: &'a StmtFunctionDef) -> Self {
        let mut body = Self::default();
        for decorator in &function.decorator_list {
            body.visit_decorator(decorator);
        }
        body.visit_parameters(&function.parameters);
        if let Some(returns) = &function.returns {
            body.visit_annotation(returns);
        }
        body.visit_body(&function.body);
        body
    }

    fn self_attribute(target: &'a Expr) -> Option<&'a str> {
        match target {
            Expr::Attribute(attribute) => match attribute.value.as_ref() {
                Expr::Name(name) if name.id.as_str() == "self" => Some(attribute.attr.as_str()),
                _ => None,
            },
            _ => None,
        }
    }

    fn name(target: &'a Expr) -> Option<&'a str> {
        match target {
            Expr::Name(name) => Some(name.id.as_str()),
            _ => None,
        }
    }

    /// The object a call hands on events from, when its argument is the variable of a
    /// loop over `<object>.events`: `order` in `for event in order.events: publish(event)`.
    /// The caller checks that the object is an aggregate; its events are read where
    /// `add_event` records them, so the call itself names no new one.
    fn recorded_events_source(&self, call: &ExprCall) -> Option<&'a Expr> {
        let Some(Expr::Name(argument)) = call.arguments.args.first() else {
            return None;
        };
        let argument = argument.id.as_str();
        self.binds.iter().find_map(|bind| match bind {
            Bind::Iterated {
                name,
                iterable: Expr::Attribute(attribute),
            } if *name == argument && attribute.attr.as_str() == AGGREGATE_EVENTS => {
                Some(attribute.value.as_ref())
            }
            _ => None,
        })
    }
}

impl<'a> Visitor<'a> for Body<'a> {
    fn visit_stmt(&mut self, statement: &'a Stmt) {
        match statement {
            Stmt::AnnAssign(node) => {
                if let Some(name) = Self::name(&node.target) {
                    self.binds.push(Bind::Declared {
                        name,
                        annotation: &node.annotation,
                        value: node.value.as_deref(),
                    });
                } else if let Some(attribute) = Self::self_attribute(&node.target) {
                    self.binds.push(Bind::SelfDeclared {
                        attribute,
                        annotation: &node.annotation,
                    });
                }
            }
            Stmt::Assign(node) => {
                if let [target] = node.targets.as_slice() {
                    if let Some(name) = Self::name(target) {
                        self.binds.push(Bind::Assigned {
                            name,
                            value: &node.value,
                        });
                    } else if let Some(attribute) = Self::self_attribute(target) {
                        self.binds.push(Bind::SelfAssigned {
                            attribute,
                            value: &node.value,
                        });
                    }
                }
            }
            Stmt::For(node) => {
                if let Some(name) = Self::name(&node.target) {
                    self.binds.push(Bind::Iterated {
                        name,
                        iterable: &node.iter,
                    });
                }
            }
            _ => {}
        }
        visitor::walk_stmt(self, statement);
    }

    fn visit_expr(&mut self, expression: &'a Expr) {
        match expression {
            Expr::Named(node) => {
                if let Some(name) = Self::name(&node.target) {
                    self.binds.push(Bind::Assigned {
                        name,
                        value: &node.value,
                    });
                }
            }
            Expr::Call(call) => self.calls.push(call),
            _ => {}
        }
        visitor::walk_expr(self, expression);
    }

    fn visit_comprehension(&mut self, comprehension: &'a Comprehension) {
        if let Some(name) = Self::name(&comprehension.target) {
            self.binds.push(Bind::Iterated {
                name,
                iterable: &comprehension.iter,
            });
        }
        visitor::walk_comprehension(self, comprehension);
    }

    fn visit_with_item(&mut self, item: &'a WithItem) {
        if let Some(name) = item.optional_vars.as_deref().and_then(Self::name) {
            self.binds.push(Bind::Assigned {
                name,
                value: &item.context_expr,
            });
        }
        visitor::walk_with_item(self, item);
    }
}

type Ancestor<'t, 'a> = (TypeValue, Option<&'t ClassSymbol<'a>>, Bindings);

/// Evaluates annotations and expressions against the symbol table.
struct Inference<'t, 'a> {
    table: &'t SymbolTable<'a>,
    attributes: RefCell<HashMap<String, Rc<HashMap<String, TypeSet>>>>,
    in_progress: RefCell<HashSet<String>>,
}

impl<'t, 'a> Inference<'t, 'a> {
    fn new(table: &'t SymbolTable<'a>) -> Self {
        Self {
            table,
            attributes: RefCell::new(HashMap::new()),
            in_progress: RefCell::new(HashSet::new()),
        }
    }

    fn one(value: TypeValue) -> TypeSet {
        BTreeSet::from([value])
    }

    /// Return the types an annotation names.
    fn evaluate(
        &self,
        annotation: Option<&Expr>,
        module: usize,
        bindings: &Bindings,
        owner: Option<&TypeValue>,
    ) -> TypeSet {
        let Some(annotation) = annotation else {
            return TypeSet::new();
        };
        match annotation {
            Expr::StringLiteral(literal) => match parse_expression(literal.value.to_str()) {
                Ok(parsed) => self.evaluate(Some(parsed.expr()), module, bindings, owner),
                Err(_) => TypeSet::new(),
            },
            Expr::Name(name) => match name.id.as_str() {
                "None" => TypeSet::new(),
                "Self" => owner
                    .map(|owner| Self::one(owner.instance()))
                    .unwrap_or_default(),
                other => match bindings.get(other) {
                    Some(bound) => bound.clone(),
                    None => self.named(annotation, module),
                },
            },
            Expr::Attribute(_) => self.named(annotation, module),
            Expr::BinOp(binary) if binary.op == Operator::BitOr => {
                let mut types = self.evaluate(Some(&binary.left), module, bindings, owner);
                types.extend(self.evaluate(Some(&binary.right), module, bindings, owner));
                types
            }
            Expr::Subscript(subscript) => {
                let arguments: &[Expr] = match subscript.slice.as_ref() {
                    Expr::Tuple(tuple) => &tuple.elts,
                    single => std::slice::from_ref(single),
                };
                self.subscripted(&subscript.value, arguments, module, bindings, owner)
            }
            _ => TypeSet::new(),
        }
    }

    fn named(&self, node: &Expr, module: usize) -> TypeSet {
        self.table
            .resolve_expression(module, node)
            .map(|resolved| Self::one(TypeValue::of(resolved)))
            .unwrap_or_default()
    }

    fn subscripted(
        &self,
        value: &Expr,
        arguments: &[Expr],
        module: usize,
        bindings: &Bindings,
        owner: Option<&TypeValue>,
    ) -> TypeSet {
        let Some(base) = self.table.resolve_expression(module, value) else {
            return TypeSet::new();
        };
        let mut evaluated: Vec<TypeSet> = arguments
            .iter()
            .map(|argument| self.evaluate(Some(argument), module, bindings, owner))
            .collect();
        if evaluated.is_empty() {
            return TypeSet::new();
        }
        if base == "type" {
            return evaluated[0]
                .iter()
                .map(|value| TypeValue {
                    is_class: true,
                    ..value.clone()
                })
                .collect();
        }
        if base == "Coroutine" {
            return evaluated.pop().unwrap_or_default();
        }
        if TRANSPARENT_WRAPPERS.contains(&base.as_str()) {
            return evaluated.swap_remove(0);
        }
        if ELEMENT_CONTAINERS.contains(&base.as_str()) {
            return Self::one(Self::container(evaluated.swap_remove(0)));
        }
        Self::one(TypeValue {
            name: base,
            is_class: false,
            arguments: evaluated,
        })
    }

    fn container(elements: TypeSet) -> TypeValue {
        TypeValue {
            name: CONTAINER_TYPE.to_owned(),
            is_class: false,
            arguments: vec![elements],
        }
    }

    fn bindings_of(symbol: &ClassSymbol<'a>, value: &TypeValue) -> Bindings {
        symbol
            .type_parameters
            .iter()
            .zip(&value.arguments)
            .map(|(parameter, argument)| ((*parameter).to_owned(), argument.clone()))
            .collect()
    }

    /// Return the bases of a class with their generic arguments evaluated.
    fn bases(&self, symbol: &ClassSymbol<'a>, bindings: &Bindings) -> Vec<TypeValue> {
        let owner = TypeValue::of(symbol.qualname.clone());
        symbol
            .bases()
            .iter()
            .flat_map(|node| self.evaluate(Some(node), symbol.module, bindings, Some(&owner)))
            .collect()
    }

    /// Return the class and its bases, nearest first, each with its bindings.
    fn ancestry(&self, value: TypeValue, seen: &mut Vec<String>) -> Vec<Ancestor<'t, 'a>> {
        let symbol = match self.table.class(&value.name) {
            Some(symbol) if !seen.contains(&value.name) => symbol,
            _ => return vec![(value, None, Bindings::new())],
        };
        let bindings = Self::bindings_of(symbol, &value);
        let bases = self.bases(symbol, &bindings);
        seen.push(value.name.clone());
        let mut chain = vec![(value, Some(symbol), bindings)];
        for base in bases {
            chain.extend(self.ancestry(base, seen));
        }
        seen.pop();
        chain
    }

    fn method(symbol: &ClassSymbol<'a>, name: &str) -> Option<Function<'a>> {
        symbol.methods.get(name).map(|node| Function {
            qualname: format!("{}.{name}", symbol.qualname),
            module: symbol.module,
            node,
        })
    }

    /// Return every body a call of `method` on `value` can run.
    ///
    /// That is the nearest definition up the bases, and the overrides of every
    /// project subclass, because the object behind an interface type is one of
    /// its implementations.
    fn definitions(&self, value: &TypeValue, method: &str) -> Vec<Definition<'a>> {
        let receiver = value.instance();
        let mut found = Vec::new();
        for (_, symbol, bindings) in self.ancestry(receiver.clone(), &mut Vec::new()) {
            if let Some(function) = symbol.and_then(|symbol| Self::method(symbol, method)) {
                found.push(Definition {
                    function,
                    owner: Some(receiver.clone()),
                    bindings,
                });
                break;
            }
        }
        for symbol in self.table.subclasses(&receiver.name) {
            if let Some(function) = Self::method(symbol, method) {
                found.push(Definition {
                    function,
                    owner: Some(TypeValue::of(symbol.qualname.clone())),
                    bindings: Bindings::new(),
                });
            }
        }
        found
    }

    /// Return what calling `method` on `value` gives back.
    fn method_returns(&self, value: &TypeValue, method: &str) -> TypeSet {
        let mut returned = TypeSet::new();
        for definition in self.definitions(value, method) {
            returned.extend(self.evaluate(
                definition.function.node.returns.as_deref(),
                definition.function.module,
                &definition.bindings,
                definition.owner.as_ref(),
            ));
        }
        if returned.is_empty() {
            return self.framework_returns(value.instance(), method);
        }
        returned
    }

    /// Use the recorded signatures of framework generic ports.
    fn framework_returns(&self, value: TypeValue, method: &str) -> TypeSet {
        for (base, symbol, _) in self.ancestry(value, &mut Vec::new()) {
            if symbol.is_some() || !GENERIC_PORTS.contains(&base.name.as_str()) {
                continue;
            }
            let Some(first) = base.arguments.first() else {
                continue;
            };
            if GENERIC_RETURNS.contains(&method) {
                return first.clone();
            }
            if GENERIC_ELEMENT_RETURNS.contains(&method) {
                return Self::one(Self::container(first.clone()));
            }
        }
        TypeSet::new()
    }

    /// Return the type of `value.name`: a declared field, an `__init__` assignment, or a property.
    fn attribute(&self, value: &TypeValue, name: &str) -> TypeSet {
        for (current, symbol, bindings) in self.ancestry(value.instance(), &mut Vec::new()) {
            let Some(symbol) = symbol else {
                continue;
            };
            if let Some(annotation) = symbol.annotations.get(name) {
                return self.evaluate(Some(annotation), symbol.module, &bindings, Some(&current));
            }
            let assigned = self.constructor_attributes(symbol, &current, &bindings);
            if let Some(types) = assigned.get(name).filter(|types| !types.is_empty()) {
                return types.clone();
            }
            if let Some(method) = symbol.methods.get(name)
                && self.is_property(symbol.module, &method.decorator_list)
            {
                return self.evaluate(
                    method.returns.as_deref(),
                    symbol.module,
                    &bindings,
                    Some(&current),
                );
            }
        }
        TypeSet::new()
    }

    fn is_property(&self, module: usize, decorators: &[Decorator]) -> bool {
        decorators.iter().any(|decorator| {
            self.table
                .resolve_expression(module, &decorator.expression)
                .is_some_and(|resolved| PROPERTY_DECORATORS.contains(&resolved.as_str()))
        })
    }

    /// Read `self.x = ...` assignments of `__init__` and `__post_init__`.
    fn constructor_attributes(
        &self,
        symbol: &ClassSymbol<'a>,
        owner: &TypeValue,
        bindings: &Bindings,
    ) -> Rc<HashMap<String, TypeSet>> {
        let key = format!("{}{:?}", symbol.qualname, owner.arguments);
        if let Some(known) = self.attributes.borrow().get(&key) {
            return Rc::clone(known);
        }
        if !self.in_progress.borrow_mut().insert(key.clone()) {
            return Rc::new(HashMap::new());
        }
        let mut attributes: HashMap<String, TypeSet> = HashMap::new();
        for name in CONSTRUCTOR_METHODS {
            let Some(function) = Self::method(symbol, name) else {
                continue;
            };
            let body = Body::of(function.node);
            let scope = self.scope_of(
                &Definition {
                    function,
                    owner: Some(owner.clone()),
                    bindings: bindings.clone(),
                },
                &body,
            );
            for bind in &body.binds {
                match bind {
                    Bind::SelfAssigned { attribute, value } => attributes
                        .entry((*attribute).to_owned())
                        .or_default()
                        .extend(self.infer(value, &scope)),
                    Bind::SelfDeclared {
                        attribute,
                        annotation,
                    } => {
                        attributes.insert(
                            (*attribute).to_owned(),
                            self.evaluate(Some(annotation), symbol.module, bindings, Some(owner)),
                        );
                    }
                    _ => {}
                }
            }
        }
        self.in_progress.borrow_mut().remove(&key);
        let attributes = Rc::new(attributes);
        self.attributes
            .borrow_mut()
            .insert(key, Rc::clone(&attributes));
        attributes
    }

    /// Build the scope of a function body: parameters, then assignments.
    fn scope_of(&self, definition: &Definition<'a>, body: &Body<'a>) -> Scope {
        let mut scope = Scope {
            module: definition.function.module,
            owner: definition.owner.clone(),
            bindings: definition.bindings.clone(),
            variables: HashMap::new(),
        };
        let parameters = &definition.function.node.parameters;
        for argument in parameters
            .posonlyargs
            .iter()
            .chain(&parameters.args)
            .chain(&parameters.kwonlyargs)
        {
            let types = self.evaluate(
                argument.parameter.annotation.as_deref(),
                scope.module,
                &scope.bindings,
                scope.owner.as_ref(),
            );
            if !types.is_empty() {
                scope
                    .variables
                    .insert(argument.parameter.name.as_str().to_owned(), types);
            }
        }
        for _ in 0..ENVIRONMENT_PASSES {
            for bind in &body.binds {
                match bind {
                    Bind::Declared {
                        name,
                        annotation,
                        value,
                    } => {
                        let declared = self.evaluate(
                            Some(annotation),
                            scope.module,
                            &scope.bindings,
                            scope.owner.as_ref(),
                        );
                        if !declared.is_empty() {
                            scope.variables.insert((*name).to_owned(), declared);
                        } else if let Some(value) = value {
                            let types = self.infer(value, &scope);
                            Self::bind(&mut scope, name, types);
                        }
                    }
                    Bind::Assigned { name, value } => {
                        let types = self.infer(value, &scope);
                        Self::bind(&mut scope, name, types);
                    }
                    Bind::Iterated { name, iterable } => {
                        let types = Self::elements(&self.infer(iterable, &scope));
                        Self::bind(&mut scope, name, types);
                    }
                    Bind::SelfAssigned { .. } | Bind::SelfDeclared { .. } => {}
                }
            }
        }
        scope
    }

    fn bind(scope: &mut Scope, name: &str, types: TypeSet) {
        if !types.is_empty() {
            scope
                .variables
                .entry(name.to_owned())
                .or_default()
                .extend(types);
        }
    }

    fn elements(types: &TypeSet) -> TypeSet {
        types
            .iter()
            .filter(|value| value.name == CONTAINER_TYPE)
            .filter_map(|value| value.arguments.first())
            .flatten()
            .cloned()
            .collect()
    }

    /// Return the possible types of an expression.
    fn infer(&self, expression: &Expr, scope: &Scope) -> TypeSet {
        match expression {
            Expr::Await(node) => self.infer(&node.value, scope),
            Expr::Named(node) => self.infer(&node.value, scope),
            Expr::If(node) => {
                let mut types = self.infer(&node.body, scope);
                types.extend(self.infer(&node.orelse, scope));
                types
            }
            Expr::BoolOp(node) => node
                .values
                .iter()
                .flat_map(|value| self.infer(value, scope))
                .collect(),
            Expr::Name(name) => self.name(name.id.as_str(), scope),
            Expr::Attribute(node) => {
                let found: TypeSet = self
                    .infer(&node.value, scope)
                    .iter()
                    .filter(|receiver| !receiver.is_class)
                    .flat_map(|receiver| self.attribute(receiver, node.attr.as_str()))
                    .collect();
                if !found.is_empty() {
                    return found;
                }
                match self.table.resolve_expression(scope.module, expression) {
                    Some(resolved) if self.table.class(&resolved).is_some() => {
                        Self::one(TypeValue {
                            is_class: true,
                            ..TypeValue::of(resolved)
                        })
                    }
                    _ => TypeSet::new(),
                }
            }
            Expr::Subscript(node) => Self::elements(&self.infer(&node.value, scope)),
            Expr::Call(node) => self.call(&node.func, scope),
            _ => TypeSet::new(),
        }
    }

    fn name(&self, name: &str, scope: &Scope) -> TypeSet {
        if let Some(owner) = &scope.owner {
            if name == "self" {
                return Self::one(owner.instance());
            }
            if name == "cls" {
                return Self::one(TypeValue {
                    is_class: true,
                    ..owner.clone()
                });
            }
        }
        if let Some(types) = scope.variables.get(name) {
            return types.clone();
        }
        let resolved = self.table.resolve(scope.module, name);
        if self.table.class(&resolved).is_some() {
            return Self::one(TypeValue {
                is_class: true,
                ..TypeValue::of(resolved)
            });
        }
        TypeSet::new()
    }

    fn call(&self, function: &Expr, scope: &Scope) -> TypeSet {
        match (function, &scope.owner) {
            (Expr::Name(name), Some(owner)) if name.id.as_str() == "super" => {
                return self.super_types(owner);
            }
            (Expr::Attribute(node), _) => {
                return self
                    .infer(&node.value, scope)
                    .iter()
                    .flat_map(|receiver| self.method_returns(receiver, node.attr.as_str()))
                    .collect();
            }
            _ => {}
        }
        let constructed: TypeSet = self
            .infer(function, scope)
            .iter()
            .filter(|value| value.is_class)
            .map(TypeValue::instance)
            .collect();
        if !constructed.is_empty() {
            return constructed;
        }
        match self.function_named(function, scope) {
            Some(symbol) => self.evaluate(
                symbol.node.returns.as_deref(),
                symbol.module,
                &Bindings::new(),
                None,
            ),
            None => TypeSet::new(),
        }
    }

    /// Return instances of the direct bases of `owner`.
    fn super_types(&self, owner: &TypeValue) -> TypeSet {
        match self.table.class(&owner.name) {
            Some(symbol) => self
                .bases(symbol, &Self::bindings_of(symbol, owner))
                .into_iter()
                .collect(),
            None => TypeSet::new(),
        }
    }

    /// Return the module-level function a call target names.
    fn function_named(&self, function: &Expr, scope: &Scope) -> Option<Function<'a>> {
        let dotted = dotted_name(function)?;
        let symbol = self
            .table
            .function(&self.table.resolve(scope.module, &dotted))?;
        Some(Function {
            qualname: symbol.qualname.clone(),
            module: symbol.module,
            node: symbol.node,
        })
    }
}

/// One call that puts an event on its way.
#[derive(Clone, Debug, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub struct Emission {
    pub event: String,
    /// `path:line` of the call.
    pub source: String,
    /// Method the event was handed to: `add_event`, `send`, or `publish`.
    pub via: String,
}

/// What a starting method can emit, and the publish calls that could not be read.
#[derive(Default)]
struct Reached {
    emissions: BTreeSet<Emission>,
    unresolved: BTreeSet<String>,
}

/// Why a method is a starting point of the analysis.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum NodeKind {
    /// Handler method that receives an event.
    OnEvent,
    /// Handler method that receives the fault of an event and undoes work.
    OnFault,
    /// Use case that emits events without being reached from a handler.
    Entry,
}

impl NodeKind {
    fn name(self) -> &'static str {
        match self {
            Self::OnEvent => "on_event",
            Self::OnFault => "on_fault",
            Self::Entry => "entry",
        }
    }

    fn of_decorator(name: &str) -> Option<Self> {
        match name {
            "on_event" => Some(Self::OnEvent),
            "on_fault" => Some(Self::OnFault),
            _ => None,
        }
    }
}

/// One starting method and the events its code can emit.
#[derive(Clone, Debug)]
pub struct FlowNode {
    pub kind: NodeKind,
    pub service: String,
    /// `Class.method` of the handler or use case.
    pub name: String,
    /// Event the method receives; None for an entry use case.
    pub event: Option<String>,
    /// Sorted by event, then by `path:line`.
    pub emissions: Vec<Emission>,
    /// `path:line` of the method, relative to the analyzed root.
    pub source: String,
}

impl FlowNode {
    /// Names of the emitted events, sorted, each once.
    pub fn emits(&self) -> Vec<&str> {
        let names: BTreeSet<&str> = self.emissions.iter().map(|e| e.event.as_str()).collect();
        names.into_iter().collect()
    }

    fn emits_event(&self, event: &str) -> bool {
        self.emissions
            .iter()
            .any(|emission| emission.event == event)
    }
}

/// An event class the flow mentions.
#[derive(Clone, Debug)]
pub struct EventInfo {
    pub name: String,
    /// `domain`, `integration`, or `unknown`.
    pub kind: &'static str,
    /// Service that declares the class; None when it is declared outside the analyzed code.
    pub service: Option<String>,
    /// `path:line` of the class.
    pub source: Option<String>,
}

/// One finding of the analysis.
#[derive(Clone, Debug)]
pub struct FlowIssue {
    pub kind: &'static str,
    /// Event name, `path:line` for an unresolved emission, or `A -> B -> A` for a cycle.
    pub subject: String,
}

/// Event flow of the analyzed services.
pub struct EventFlow {
    pub events: Vec<EventInfo>,
    pub nodes: Vec<FlowNode>,
    pub issues: Vec<FlowIssue>,
    /// Language of the lenses and diagnostics; English unless set.
    pub language: Language,
}

impl EventFlow {
    /// Find which handler receives which event and which events it emits.
    pub fn analyze(table: &SymbolTable<'_>) -> Self {
        let mut analysis = Analysis {
            table,
            inference: Inference::new(table),
            unresolved: BTreeSet::new(),
        };
        let mut nodes = analysis.handler_nodes();
        let emitted_by_handlers: HashSet<String> = nodes
            .iter()
            .flat_map(|node| node.emissions.iter().map(|emission| emission.event.clone()))
            .collect();
        nodes.extend(analysis.entry_nodes(&emitted_by_handlers));
        nodes.sort_by(|left, right| {
            (&left.service, &left.name, left.kind.name()).cmp(&(
                &right.service,
                &right.name,
                right.kind.name(),
            ))
        });
        let events = analysis.events(&nodes);
        let issues = analysis.issues(&nodes);
        Self {
            events,
            nodes,
            issues,
            language: Language::default(),
        }
    }

    /// Return every loop of `@on_event` handlers, each starting at its first node.
    pub fn cycles(&self) -> Vec<Vec<&FlowNode>> {
        Self::cycles_of(&self.nodes)
    }

    fn cycles_of(nodes: &[FlowNode]) -> Vec<Vec<&FlowNode>> {
        let handlers: Vec<&FlowNode> = nodes
            .iter()
            .filter(|node| node.kind == NodeKind::OnEvent)
            .collect();
        let mut found = Vec::new();
        for start in 0..handlers.len() {
            Self::walk(&handlers, &mut vec![start], &mut found);
        }
        found
    }

    fn walk<'n>(
        handlers: &[&'n FlowNode],
        path: &mut Vec<usize>,
        found: &mut Vec<Vec<&'n FlowNode>>,
    ) {
        let last = handlers[path[path.len() - 1]];
        for (index, following) in handlers.iter().enumerate() {
            let received = following.event.as_deref().unwrap_or_default();
            if !last.emits_event(received) {
                continue;
            }
            if index == path[0] {
                found.push(path.iter().map(|step| handlers[*step]).collect());
            } else if index > path[0] && !path.contains(&index) {
                path.push(index);
                Self::walk(handlers, path, found);
                path.pop();
            }
        }
    }

    /// Return what is undone, in order, when `failing` cannot handle its event.
    ///
    /// The runtime publishes `<event>.fault`, runs the `@on_fault(<event>)` handlers, and
    /// only after they complete publishes the fault of the event that caused `<event>`.
    /// So the path ends at the first event that has no `@on_fault` handler: that event
    /// is the last step, with no handlers, and nothing before it is undone.
    pub fn rollback(&self, failing: &FlowNode) -> Vec<(String, Vec<&FlowNode>)> {
        let mut steps = Vec::new();
        let mut pending: Vec<String> = failing.event.iter().cloned().collect();
        let mut seen: HashSet<String> = HashSet::new();
        let mut next = 0;
        while next < pending.len() {
            let event = pending[next].clone();
            next += 1;
            if !seen.insert(event.clone()) {
                continue;
            }
            let handlers = self
                .nodes
                .iter()
                .filter(|node| {
                    node.kind == NodeKind::OnFault && node.event.as_deref() == Some(event.as_str())
                })
                .collect();
            let handlers: Vec<&FlowNode> = handlers;
            if !handlers.is_empty() {
                pending.extend(
                    self.nodes
                        .iter()
                        .filter(|node| node.kind == NodeKind::OnEvent && node.emits_event(&event))
                        .filter_map(|node| node.event.clone()),
                );
            }
            steps.push((event, handlers));
        }
        steps
    }

    /// Return the JSON form of the model.
    pub fn to_json(&self) -> Value {
        let events: Vec<Value> = self
            .events
            .iter()
            .map(|event| {
                json!({
                    "name": event.name,
                    "kind": event.kind,
                    "service": event.service,
                    "source": event.source,
                })
            })
            .collect();
        let nodes: Vec<Value> = self
            .nodes
            .iter()
            .map(|node| {
                let emissions: Vec<Value> = node
                    .emissions
                    .iter()
                    .map(|e| json!({"event": e.event, "via": e.via, "source": e.source}))
                    .collect();
                json!({
                    "kind": node.kind.name(),
                    "service": node.service,
                    "name": node.name,
                    "event": node.event,
                    "emits": node.emits(),
                    "emissions": emissions,
                    "source": node.source,
                })
            })
            .collect();
        let issues: Vec<Value> = self
            .issues
            .iter()
            .map(|issue| json!({"kind": issue.kind, "subject": issue.subject}))
            .collect();
        let cycles: Vec<Value> = self
            .cycles()
            .iter()
            .map(|cycle| {
                cycle
                    .iter()
                    .map(|node| {
                        json!({
                            "service": node.service,
                            "name": node.name,
                            "receives": node.event,
                            "source": node.source,
                        })
                    })
                    .collect()
            })
            .collect();
        let rollbacks: Vec<Value> = self
            .nodes
            .iter()
            .filter(|node| node.kind == NodeKind::OnEvent)
            .map(|node| {
                let steps: Vec<Value> = self
                    .rollback(node)
                    .iter()
                    .map(|(event, handlers)| {
                        let handlers: Vec<Value> = handlers
                            .iter()
                            .map(|h| json!({"service": h.service, "name": h.name}))
                            .collect();
                        json!({"event": event, "handlers": handlers})
                    })
                    .collect();
                json!({
                    "service": node.service,
                    "name": node.name,
                    "event": node.event,
                    "steps": steps,
                })
            })
            .collect();
        json!({
            "schema_version": SCHEMA_VERSION,
            "events": events,
            "nodes": nodes,
            "issues": issues,
            "cycles": cycles,
            "rollbacks": rollbacks,
        })
    }
}

/// Applies the Spakky rules: which methods start a flow and which calls emit.
struct Analysis<'t, 'a> {
    table: &'t SymbolTable<'a>,
    inference: Inference<'t, 'a>,
    unresolved: BTreeSet<String>,
}

impl<'t, 'a> Analysis<'t, 'a> {
    fn last_segment(name: &str) -> &str {
        name.rsplit('.').next().unwrap_or(name)
    }

    /// Return the kind of a framework event base; None for any other name.
    fn event_root(name: &str) -> Option<&'static str> {
        match name {
            "AbstractDomainEvent" => Some("domain"),
            "AbstractIntegrationEvent" => Some("integration"),
            "AbstractEvent" => Some("unknown"),
            _ => None,
        }
    }

    /// Return the original name of a decorator, whatever alias it was imported as.
    fn decorator_name(&self, module: usize, decorator: &Decorator) -> Option<String> {
        self.table
            .resolve_expression(module, &decorator.expression)
            .map(|resolved| Self::last_segment(&resolved).to_owned())
    }

    fn is_decorated(&self, symbol: &ClassSymbol<'a>, names: &[&str]) -> bool {
        symbol.node.decorator_list.iter().any(|decorator| {
            self.decorator_name(symbol.module, decorator)
                .is_some_and(|name| names.contains(&name.as_str()))
        })
    }

    /// Tell whether a class derives from a framework event base.
    fn is_event(&self, qualname: &str, seen: &mut Vec<String>) -> bool {
        if Self::event_root(qualname).is_some() {
            return true;
        }
        let symbol = match self.table.class(qualname) {
            Some(symbol) if !seen.iter().any(|name| name == qualname) => symbol,
            _ => return false,
        };
        seen.push(qualname.to_owned());
        let derived = symbol.bases().iter().any(|node| {
            self.table
                .resolve_expression(symbol.module, node)
                .is_some_and(|base| self.is_event(&base, seen))
        });
        seen.pop();
        derived
    }

    fn event_kind(&self, qualname: &str, seen: &mut Vec<String>) -> &'static str {
        if let Some(kind) = Self::event_root(qualname) {
            return kind;
        }
        let symbol = match self.table.class(qualname) {
            Some(symbol) if !seen.iter().any(|name| name == qualname) => symbol,
            _ => return "unknown",
        };
        seen.push(qualname.to_owned());
        let mut kind = "unknown";
        for node in symbol.bases() {
            let Some(base) = self.table.resolve_expression(symbol.module, node) else {
                continue;
            };
            if self.is_event(&base, seen) {
                kind = self.event_kind(&base, seen);
                break;
            }
        }
        seen.pop();
        kind
    }

    fn place(&self, module: usize, node: &impl Ranged) -> String {
        let module = &self.table.modules[module];
        format!("{}:{}", module.path, module.line(node.start()))
    }

    /// Return everything reachable from a method of a class.
    fn reach(&self, symbol: &ClassSymbol<'a>, method: &str) -> Reached {
        let mut reached = Reached::default();
        if let Some(function) = Inference::method(symbol, method) {
            let start = Definition {
                function,
                owner: Some(TypeValue::of(symbol.qualname.clone())),
                bindings: Bindings::new(),
            };
            self.visit(&start, &mut HashSet::new(), &mut reached);
        }
        reached
    }

    fn visit(
        &self,
        definition: &Definition<'a>,
        seen: &mut HashSet<(String, Option<TypeValue>)>,
        reached: &mut Reached,
    ) {
        if !seen.insert((
            definition.function.qualname.clone(),
            definition.owner.clone(),
        )) {
            return;
        }
        let body = Body::of(definition.function.node);
        let scope = self.inference.scope_of(definition, &body);
        for call in &body.calls {
            if self.record_emission(call, definition, &scope, &body, reached) {
                continue;
            }
            for callee in self.callees(call, &scope) {
                self.visit(&callee, seen, reached);
            }
        }
    }

    /// Record a publish call. Returns false when the call is an ordinary one.
    fn record_emission(
        &self,
        call: &ExprCall,
        definition: &Definition<'a>,
        scope: &Scope,
        body: &Body<'a>,
        reached: &mut Reached,
    ) -> bool {
        let Expr::Attribute(target) = call.func.as_ref() else {
            return false;
        };
        let method = target.attr.as_str();
        if method != AGGREGATE_EMIT_METHOD && !PUBLISH_METHODS.contains(&method) {
            return false;
        }
        let source = self.place(definition.function.module, call);
        let argument = match call.arguments.args.first() {
            Some(first) => self.inference.infer(first, scope),
            None => TypeSet::new(),
        };
        let mut emitted = false;
        for value in &argument {
            if !value.is_class && self.is_event(&value.name, &mut Vec::new()) {
                emitted = true;
                reached.emissions.insert(Emission {
                    event: Self::last_segment(&value.name).to_owned(),
                    source: source.clone(),
                    via: method.to_owned(),
                });
            }
        }
        if emitted {
            return true;
        }
        let hands_to_publisher = method == AGGREGATE_EMIT_METHOD
            || self
                .inference
                .infer(&target.value, scope)
                .iter()
                .any(|value| PUBLISHER_TYPES.contains(&value.name.as_str()));
        let forwards_recorded = body
            .recorded_events_source(call)
            .is_some_and(|source| self.is_aggregate(source, scope));
        if hands_to_publisher && !forwards_recorded {
            reached.unresolved.insert(source);
        }
        hands_to_publisher
    }

    /// Whether every type the expression can have is an aggregate root.
    fn is_aggregate(&self, expression: &Expr, scope: &Scope) -> bool {
        let types = self.inference.infer(expression, scope);
        !types.is_empty()
            && types.iter().all(|value| {
                !value.is_class
                    && self
                        .inference
                        .ancestry(value.clone(), &mut Vec::new())
                        .iter()
                        .any(|(ancestor, _, _)| {
                            Self::last_segment(&ancestor.name) == AGGREGATE_ROOT
                        })
            })
    }

    fn callees(&self, call: &ExprCall, scope: &Scope) -> Vec<Definition<'a>> {
        if let Expr::Attribute(target) = call.func.as_ref() {
            return self
                .inference
                .infer(&target.value, scope)
                .iter()
                .flat_map(|value| self.inference.definitions(value, target.attr.as_str()))
                .collect();
        }
        if let Some(function) = self.inference.function_named(&call.func, scope) {
            return vec![Definition {
                function,
                owner: None,
                bindings: Bindings::new(),
            }];
        }
        self.inference
            .infer(&call.func, scope)
            .iter()
            .filter(|value| value.is_class)
            .flat_map(|value| {
                CONSTRUCTOR_METHODS
                    .iter()
                    .flat_map(|method| self.inference.definitions(value, method))
            })
            .collect()
    }

    fn node(
        &mut self,
        kind: NodeKind,
        symbol: &ClassSymbol<'a>,
        method: &StmtFunctionDef,
        event: Option<String>,
        reached: Reached,
    ) -> FlowNode {
        self.unresolved.extend(reached.unresolved);
        FlowNode {
            kind,
            service: self.table.modules[symbol.module].service.clone(),
            name: format!("{}.{}", symbol.name, method.name.as_str()),
            event,
            emissions: reached.emissions.into_iter().collect(),
            source: self.place(symbol.module, &method.name),
        }
    }

    /// Return the methods of a class in the order they are written, each name once.
    fn methods(symbol: &ClassSymbol<'a>) -> Vec<&'a StmtFunctionDef> {
        symbol
            .node
            .body
            .iter()
            .filter_map(|item| match item {
                Stmt::FunctionDef(method) => Some(method),
                _ => None,
            })
            .filter(|method| {
                symbol
                    .methods
                    .get(method.name.as_str())
                    .is_some_and(|kept| std::ptr::eq(*kept, *method))
            })
            .collect()
    }

    fn handler_nodes(&mut self) -> Vec<FlowNode> {
        let mut nodes = Vec::new();
        for symbol in &self.table.classes {
            if !self.is_decorated(symbol, &HANDLER_DECORATORS) {
                continue;
            }
            for method in Self::methods(symbol) {
                for decorator in &method.decorator_list {
                    let Expr::Call(call) = &decorator.expression else {
                        continue;
                    };
                    let Some(received) = call.arguments.args.first() else {
                        continue;
                    };
                    if !matches!(received, Expr::Name(_) | Expr::Attribute(_)) {
                        continue;
                    }
                    let kind = self
                        .decorator_name(symbol.module, decorator)
                        .and_then(|name| NodeKind::of_decorator(&name));
                    let event = self.table.resolve_expression(symbol.module, received);
                    let (Some(kind), Some(event)) = (kind, event) else {
                        continue;
                    };
                    let reached = self.reach(symbol, method.name.as_str());
                    let event = Self::last_segment(&event).to_owned();
                    nodes.push(self.node(kind, symbol, method, Some(event), reached));
                }
            }
        }
        nodes
    }

    /// Use cases that emit an event no handler emits: where a flow begins.
    fn entry_nodes(&mut self, emitted_by_handlers: &HashSet<String>) -> Vec<FlowNode> {
        let mut nodes = Vec::new();
        for symbol in &self.table.classes {
            if !self.is_decorated(symbol, &USE_CASE_DECORATORS) {
                continue;
            }
            for name in USE_CASE_METHODS {
                let Some(method) = symbol.methods.get(name) else {
                    continue;
                };
                let mut reached = self.reach(symbol, name);
                reached
                    .emissions
                    .retain(|emission| !emitted_by_handlers.contains(&emission.event));
                if !reached.emissions.is_empty() {
                    nodes.push(self.node(NodeKind::Entry, symbol, method, None, reached));
                }
            }
        }
        nodes
    }

    fn events(&self, nodes: &[FlowNode]) -> Vec<EventInfo> {
        let mut mentioned: BTreeSet<&str> = BTreeSet::new();
        for node in nodes {
            mentioned.extend(
                node.emissions
                    .iter()
                    .map(|emission| emission.event.as_str()),
            );
            mentioned.extend(node.event.as_deref());
        }
        let mut declared: HashMap<&str, &ClassSymbol<'a>> = HashMap::new();
        for symbol in &self.table.classes {
            if self.is_event(&symbol.qualname, &mut Vec::new()) {
                declared.insert(symbol.name, symbol);
            }
        }
        mentioned
            .into_iter()
            .map(|name| match declared.get(name) {
                Some(symbol) => EventInfo {
                    name: name.to_owned(),
                    kind: self.event_kind(&symbol.qualname, &mut Vec::new()),
                    service: Some(self.table.modules[symbol.module].service.clone()),
                    source: Some(self.place(symbol.module, &symbol.node.name)),
                },
                None => EventInfo {
                    name: name.to_owned(),
                    kind: "unknown",
                    service: None,
                    source: None,
                },
            })
            .collect()
    }

    fn issues(&self, nodes: &[FlowNode]) -> Vec<FlowIssue> {
        let mut emitted: BTreeSet<&str> = BTreeSet::new();
        let mut received: BTreeSet<&str> = BTreeSet::new();
        let mut undone: BTreeSet<&str> = BTreeSet::new();
        for node in nodes {
            emitted.extend(
                node.emissions
                    .iter()
                    .map(|emission| emission.event.as_str()),
            );
            match node.kind {
                NodeKind::OnEvent => received.extend(node.event.as_deref()),
                NodeKind::OnFault => undone.extend(node.event.as_deref()),
                NodeKind::Entry => {}
            }
        }
        let issue = |kind: &'static str, subject: &str| FlowIssue {
            kind,
            subject: subject.to_owned(),
        };
        let mut found: Vec<FlowIssue> = self
            .unresolved
            .iter()
            .map(|place| issue("unresolved_emission", place))
            .collect();
        found.extend(
            emitted
                .difference(&received)
                .map(|event| issue("no_subscriber", event)),
        );
        found.extend(
            received
                .difference(&undone)
                .map(|event| issue("no_fault_handler", event)),
        );
        for cycle in EventFlow::cycles_of(nodes) {
            let mut names: Vec<&str> = cycle
                .iter()
                .map(|node| node.event.as_deref().unwrap_or_default())
                .collect();
            names.push(names[0]);
            found.push(FlowIssue {
                kind: "event_cycle",
                subject: names.join(" -> "),
            });
        }
        found
    }
}

/// What an editor shows at a file and line.
impl EventFlow {
    fn receivers(&self, event: &str) -> Vec<Place> {
        let mut places: Vec<Place> = self
            .nodes
            .iter()
            .filter(|node| node.kind == NodeKind::OnEvent && node.event.as_deref() == Some(event))
            .map(|node| Place::parse(&node.source))
            .collect();
        places.sort();
        places
    }

    fn emitted_at(&self, event: &str) -> Vec<Place> {
        let places: BTreeSet<Place> = self
            .nodes
            .iter()
            .flat_map(|node| &node.emissions)
            .filter(|emission| emission.event == event)
            .map(|emission| Place::parse(&emission.source))
            .collect();
        places.into_iter().collect()
    }

    /// Return where the event at this line goes to or comes from.
    ///
    /// On a publish call: the handlers that receive the event. On a handler:
    /// the publish calls that emit the event it receives.
    pub fn targets(&self, path: &str, line: u32) -> BTreeSet<Place> {
        let here = Place {
            path: path.to_owned(),
            line,
        };
        let mut found = BTreeSet::new();
        for node in &self.nodes {
            for emission in &node.emissions {
                if Place::parse(&emission.source) == here {
                    found.extend(self.receivers(&emission.event));
                }
            }
            if let (true, Some(event)) = (Place::parse(&node.source) == here, &node.event) {
                found.extend(self.emitted_at(event));
            }
        }
        for event in &self.events {
            if event.source.as_deref().map(Place::parse).as_ref() == Some(&here) {
                found.extend(self.emitted_at(&event.name));
                found.extend(self.receivers(&event.name));
            }
        }
        found
    }

    /// Return the lines of text to show above the handlers and publish calls of a file.
    pub fn lenses(&self, path: &str) -> Vec<Lens> {
        // Lenses of one line read in this order: where the event comes from, where it
        // goes, what is undone on failure, and last the link to the whole flow.
        let language = self.language;
        let mut unique: BTreeMap<(Place, u8, String), Lens> = BTreeMap::new();
        let mut add = |place: Place, rank: u8, title: String, targets: Vec<Place>| {
            let action = if rank == LENS_RANK_FLOW {
                LensAction::ShowEventFlow
            } else {
                LensAction::ShowTargets
            };
            unique.insert(
                (place.clone(), rank, title.clone()),
                Lens {
                    place,
                    title,
                    targets,
                    action,
                },
            );
        };
        for event in &self.events {
            let Some(place) = event.source.as_deref().map(Place::parse) else {
                continue;
            };
            if place.path != path {
                continue;
            }
            let emitted_at = self.emitted_at(&event.name);
            let receivers = self.receivers(&event.name);
            add(
                place.clone(),
                LENS_RANK_EMITTED,
                language.emitted_at(emitted_at.len()),
                emitted_at,
            );
            add(
                place,
                LENS_RANK_RECEIVED,
                language.received_by(receivers.len()),
                receivers,
            );
        }
        for node in &self.nodes {
            let place = Place::parse(&node.source);
            if place.path == path {
                add(
                    place.clone(),
                    LENS_RANK_FLOW,
                    language.show_event_flow(),
                    Vec::new(),
                );
            }
            if let (true, Some(event)) = (place.path == path, &node.event) {
                let emitted_at = self.emitted_at(event);
                let subject = if node.kind == NodeKind::OnFault {
                    format!("{event}.fault: {event}")
                } else {
                    format!("{event}:")
                };
                let title = format!("{subject} {}", language.emitted_at(emitted_at.len()));
                add(place.clone(), LENS_RANK_EMITTED, title, emitted_at);
            }
            if place.path == path && node.kind == NodeKind::OnEvent {
                let undoers: Vec<Place> = self
                    .rollback(node)
                    .iter()
                    .flat_map(|(_, handlers)| handlers.iter().map(|h| Place::parse(&h.source)))
                    .collect();
                let title = language.undone_by(undoers.len());
                add(place, LENS_RANK_UNDONE, title, undoers);
            }
            for emission in &node.emissions {
                let at = Place::parse(&emission.source);
                if at.path != path {
                    continue;
                }
                let receivers = self.receivers(&emission.event);
                let title = format!(
                    "{}: {}",
                    emission.event,
                    language.received_by(receivers.len())
                );
                add(at, LENS_RANK_RECEIVED, title, receivers);
            }
        }
        unique.into_values().collect()
    }

    /// Return every problem of the flow, each on the line that causes it.
    pub fn findings(&self) -> Vec<Finding> {
        let mut found = Vec::new();
        let finding = |place: Place,
                       severity: Severity,
                       code: &'static str,
                       arguments: Map<String, Value>,
                       message: String| Finding {
            place,
            code,
            arguments,
            // The flow model keeps the line of an emission, not where in the line it is.
            column: WHOLE_LINE,
            severity,
            message,
            related: Vec::new(),
            parameter: None,
        };
        for cycle in self.cycles() {
            let mut names: Vec<&str> = cycle
                .iter()
                .map(|node| node.event.as_deref().unwrap_or_default())
                .collect();
            names.push(names[0]);
            let cycle_text = names.join(" -> ");
            let mut members = Vec::new();
            for (position, node) in cycle.iter().enumerate() {
                let following = cycle[(position + 1) % cycle.len()];
                for emission in &node.emissions {
                    if Some(emission.event.as_str()) != following.event.as_deref() {
                        continue;
                    }
                    let member = Related {
                        place: Place::parse(&emission.source),
                        message: self.language.emits_here(&node.name, &emission.event),
                    };
                    let message = self.language.event_cycle(
                        &cycle_text,
                        &emission.event,
                        node.event.as_deref().unwrap_or_default(),
                    );
                    let named = arguments([
                        ("chain", json!(names)),
                        ("emitted", json!(emission.event)),
                        ("back_to", json!(node.event.as_deref().unwrap_or_default())),
                    ]);
                    members.push((member, message, named));
                }
            }
            for (member, message, named) in &members {
                let mut cycle_finding = finding(
                    member.place.clone(),
                    Severity::Error,
                    EVENT_CYCLE,
                    named.clone(),
                    message.clone(),
                );
                cycle_finding.related = members
                    .iter()
                    .map(|(other, _, _)| other)
                    .filter(|other| *other != member)
                    .cloned()
                    .collect();
                found.push(cycle_finding);
            }
        }
        for issue in &self.issues {
            match issue.kind {
                "unresolved_emission" => found.push(finding(
                    Place::parse(&issue.subject),
                    Severity::Warning,
                    UNREADABLE_EMISSION,
                    Map::new(),
                    self.language.unreadable_emission(),
                )),
                "no_subscriber" => {
                    found.extend(self.emitted_at(&issue.subject).into_iter().map(|place| {
                        finding(
                            place,
                            Severity::Information,
                            NO_RECEIVER,
                            arguments([("event", json!(issue.subject))]),
                            self.language.no_receiver(&issue.subject),
                        )
                    }));
                }
                "no_fault_handler" => {
                    found.extend(self.emitted_at(&issue.subject).into_iter().map(|place| {
                        finding(
                            place,
                            Severity::Information,
                            NO_FAULT_HANDLER,
                            arguments([("event", json!(issue.subject))]),
                            self.language.no_fault_handler(&issue.subject),
                        )
                    }));
                }
                _ => {}
            }
        }
        found
    }

    /// Describe the flow around the handler or use case at this line.
    ///
    /// None when the line is not inside a method the flow starts from.
    pub fn focus(&self, path: &str, line: u32) -> Option<Value> {
        let index = self.node_at(path, line)?;
        let node = &self.nodes[index];
        let rollback: Vec<Value> = self
            .rollback(node)
            .iter()
            .map(|(event, handlers)| {
                let handlers: Vec<Value> = handlers.iter().map(|h| Self::describe(h)).collect();
                json!({"event": event, "handlers": handlers})
            })
            .collect();
        let cycles: Vec<String> = self
            .cycles()
            .iter()
            .filter(|cycle| cycle.iter().any(|member| std::ptr::eq(*member, node)))
            .map(|cycle| {
                let mut names: Vec<&str> = cycle
                    .iter()
                    .map(|member| member.event.as_deref().unwrap_or_default())
                    .collect();
                names.push(names[0]);
                names.join(" -> ")
            })
            .collect();
        Some(json!({
            "node": Self::describe(node),
            "before": self.hops(index, false),
            "after": self.hops(index, true),
            "rollback": rollback,
            "cycles": cycles,
        }))
    }

    /// Find the starting method that emits at the line, or else the nearest one above it.
    fn node_at(&self, path: &str, line: u32) -> Option<usize> {
        let here = Place {
            path: path.to_owned(),
            line,
        };
        let emitting = self.nodes.iter().position(|node| {
            node.emissions
                .iter()
                .any(|e| Place::parse(&e.source) == here)
        });
        if emitting.is_some() {
            return emitting;
        }
        let mut nearest: Option<(u32, usize)> = None;
        for (index, node) in self.nodes.iter().enumerate() {
            let place = Place::parse(&node.source);
            if place.path != path || place.line > line {
                continue;
            }
            if nearest.is_none_or(|(best, _)| place.line > best) {
                nearest = Some((place.line, index));
            }
        }
        nearest.map(|(_, index)| index)
    }

    /// Walk the flow away from a node, one list of methods per step.
    fn hops(&self, start: usize, forward: bool) -> Vec<Vec<Value>> {
        let mut hops = Vec::new();
        let mut seen = vec![start];
        let mut current = vec![start];
        while !current.is_empty() {
            let mut following = Vec::new();
            for (index, node) in self.nodes.iter().enumerate() {
                if seen.contains(&index) || node.kind == NodeKind::OnFault {
                    continue;
                }
                let linked = current.iter().any(|member| {
                    let member = &self.nodes[*member];
                    let (emitter, receiver) = if forward {
                        (member, node)
                    } else {
                        (node, member)
                    };
                    receiver
                        .event
                        .as_deref()
                        .is_some_and(|event| emitter.emits_event(event))
                });
                if linked {
                    seen.push(index);
                    following.push(index);
                }
            }
            if !following.is_empty() {
                hops.push(
                    following
                        .iter()
                        .map(|index| Self::describe(&self.nodes[*index]))
                        .collect(),
                );
            }
            current = following;
        }
        hops
    }

    fn describe(node: &FlowNode) -> Value {
        json!({
            "kind": node.kind.name(),
            "service": node.service,
            "name": node.name,
            "receives": node.event,
            "emits": node.emits(),
            "place": Place::parse(&node.source),
        })
    }
}
