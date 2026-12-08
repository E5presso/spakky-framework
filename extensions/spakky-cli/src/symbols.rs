//! Stage 2: the classes, functions, and imports of every module, with name resolution.

use std::cell::RefCell;
use std::collections::HashMap;

use ruff_python_ast::{Expr, Stmt, StmtClassDef, StmtFunctionDef, TypeParam};

use crate::source::Module;

/// How many `__init__` re-exports a name is followed through.
const REEXPORT_DEPTH: u8 = 8;

/// A class declared at module level.
pub struct ClassSymbol<'a> {
    pub qualname: String,
    pub name: &'a str,
    /// Index of the declaring module in the table's module list.
    pub module: usize,
    pub node: &'a StmtClassDef,
    pub methods: HashMap<&'a str, &'a StmtFunctionDef>,
    /// Names of the class's type variables, in declaration order.
    pub type_parameters: Vec<&'a str>,
    /// Class-level `name: Type` declarations.
    pub annotations: HashMap<&'a str, &'a Expr>,
}

impl<'a> ClassSymbol<'a> {
    /// Return the base class expressions, without keyword arguments.
    pub fn bases(&self) -> &'a [Expr] {
        match &self.node.arguments {
            Some(arguments) => &arguments.args,
            None => &[],
        }
    }
}

/// A function declared at module level.
pub struct FunctionSymbol<'a> {
    pub qualname: String,
    pub module: usize,
    pub node: &'a StmtFunctionDef,
}

/// Classes, functions, and imports of every module.
pub struct SymbolTable<'a> {
    pub modules: &'a [Module],
    module_index: HashMap<&'a str, usize>,
    pub classes: Vec<ClassSymbol<'a>>,
    class_index: HashMap<String, usize>,
    pub functions: Vec<FunctionSymbol<'a>>,
    function_index: HashMap<String, usize>,
    imports: Vec<HashMap<&'a str, String>>,
    /// Indexes of the classes that name a type as a direct base.
    direct_subclasses: HashMap<String, Vec<usize>>,
    /// Answers of `module_named` for names that are not exact module names.
    loose_modules: RefCell<HashMap<String, Option<usize>>>,
}

impl<'a> SymbolTable<'a> {
    pub fn new(modules: &'a [Module]) -> Self {
        let mut table = Self {
            modules,
            module_index: HashMap::new(),
            classes: Vec::new(),
            class_index: HashMap::new(),
            functions: Vec::new(),
            function_index: HashMap::new(),
            imports: Vec::with_capacity(modules.len()),
            loose_modules: RefCell::new(HashMap::new()),
            direct_subclasses: HashMap::new(),
        };
        for (index, module) in modules.iter().enumerate() {
            table.module_index.insert(module.name.as_str(), index);
            table.declare(index, module);
        }
        let mut direct: HashMap<String, Vec<usize>> = HashMap::new();
        for (index, symbol) in table.classes.iter().enumerate() {
            for base in symbol.bases() {
                if let Some(target) = table.resolve_expression(symbol.module, base) {
                    direct.entry(target).or_default().push(index);
                }
            }
        }
        table.direct_subclasses = direct;
        table
    }

    fn declare(&mut self, index: usize, module: &'a Module) {
        let mut imports: HashMap<&'a str, String> = HashMap::new();
        for statement in &module.ast.body {
            match statement {
                Stmt::ImportFrom(node) => {
                    let origin = Self::import_origin(
                        module,
                        node.level,
                        node.module.as_ref().map(|m| m.as_str()),
                    );
                    for alias in &node.names {
                        let local = alias.asname.as_ref().unwrap_or(&alias.name).as_str();
                        imports.insert(local, format!("{origin}.{}", alias.name.as_str()));
                    }
                }
                Stmt::Import(node) => {
                    for alias in &node.names {
                        let full = alias.name.as_str();
                        match &alias.asname {
                            Some(asname) => imports.insert(asname.as_str(), full.to_owned()),
                            None => {
                                let head = full.split('.').next().unwrap_or(full);
                                imports.insert(head, head.to_owned())
                            }
                        };
                    }
                }
                Stmt::ClassDef(node) => {
                    let qualname = Self::qualify(&module.name, node.name.as_str());
                    let methods = node
                        .body
                        .iter()
                        .filter_map(|item| match item {
                            Stmt::FunctionDef(method) => Some((method.name.as_str(), method)),
                            _ => None,
                        })
                        .collect();
                    let symbol = ClassSymbol {
                        qualname: qualname.clone(),
                        name: node.name.as_str(),
                        module: index,
                        node,
                        methods,
                        type_parameters: node
                            .type_params
                            .iter()
                            .flat_map(|parameters| parameters.iter())
                            .filter_map(|parameter| match parameter {
                                TypeParam::TypeVar(variable) => Some(variable.name.as_str()),
                                _ => None,
                            })
                            .collect(),
                        annotations: node
                            .body
                            .iter()
                            .filter_map(|item| match item {
                                Stmt::AnnAssign(declared) => match declared.target.as_ref() {
                                    Expr::Name(name) => {
                                        Some((name.id.as_str(), declared.annotation.as_ref()))
                                    }
                                    _ => None,
                                },
                                _ => None,
                            })
                            .collect(),
                    };
                    // A name declared twice in one module keeps its first position and its last body.
                    match self.class_index.get(&qualname) {
                        Some(existing) => self.classes[*existing] = symbol,
                        None => {
                            self.class_index.insert(qualname, self.classes.len());
                            self.classes.push(symbol);
                        }
                    }
                }
                Stmt::FunctionDef(node) => {
                    let qualname = Self::qualify(&module.name, node.name.as_str());
                    let symbol = FunctionSymbol {
                        qualname: qualname.clone(),
                        module: index,
                        node,
                    };
                    match self.function_index.get(&qualname) {
                        Some(existing) => self.functions[*existing] = symbol,
                        None => {
                            self.function_index.insert(qualname, self.functions.len());
                            self.functions.push(symbol);
                        }
                    }
                }
                _ => {}
            }
        }
        self.imports.push(imports);
    }

    fn qualify(module: &str, name: &str) -> String {
        format!("{module}.{name}")
    }

    fn import_origin(module: &Module, level: u32, imported: Option<&str>) -> String {
        if level == 0 {
            return imported.unwrap_or_default().to_owned();
        }
        let mut parts: Vec<&str> = if module.package.is_empty() {
            Vec::new()
        } else {
            module.package.split('.').collect()
        };
        parts.truncate(parts.len().saturating_sub(level as usize - 1));
        parts.extend(imported);
        parts.join(".")
    }

    pub fn class(&self, qualname: &str) -> Option<&ClassSymbol<'a>> {
        self.class_index
            .get(qualname)
            .map(|index| &self.classes[*index])
    }

    pub fn function(&self, qualname: &str) -> Option<&FunctionSymbol<'a>> {
        self.function_index
            .get(qualname)
            .map(|index| &self.functions[*index])
    }

    /// Return every project class deriving from `qualname`, directly or not.
    pub fn subclasses(&self, qualname: &str) -> Vec<&ClassSymbol<'a>> {
        let mut found: Vec<usize> = Vec::new();
        self.collect_subclasses(qualname, &mut found);
        found
            .into_iter()
            .map(|index| &self.classes[index])
            .collect()
    }

    fn collect_subclasses(&self, qualname: &str, found: &mut Vec<usize>) {
        for child in self.direct_subclasses.get(qualname).into_iter().flatten() {
            if !found.contains(child) {
                found.push(*child);
                self.collect_subclasses(&self.classes[*child].qualname, found);
            }
        }
    }

    fn is_declared(&self, qualname: &str) -> bool {
        self.class_index.contains_key(qualname) || self.function_index.contains_key(qualname)
    }

    /// Return what `dotted` names when written in the module.
    ///
    /// The result is the qualified name of a project class or function when one
    /// is found, and otherwise the last segment of the name it was imported as,
    /// so outside names compare by their original name rather than a local alias.
    pub fn resolve(&self, module: usize, dotted: &str) -> String {
        let target = self.imported(module, dotted);
        match self.declared(&target) {
            Some(declared) => declared,
            None => target.rsplit('.').next().unwrap_or(&target).to_owned(),
        }
    }

    /// Return the full dotted name `dotted` stands for when written in the module.
    ///
    /// Like [`Self::resolve`], but a name from outside the project keeps the
    /// module it was imported from (`spakky.plugins.fastapi.routes.get`), so
    /// two outside names that only share their last segment stay apart.
    pub fn origin(&self, module: usize, dotted: &str) -> String {
        let target = self.imported(module, dotted);
        self.declared(&target).unwrap_or(target)
    }

    /// `dotted` with its first segment replaced by what the module imported it as.
    fn imported(&self, module: usize, dotted: &str) -> String {
        let (head, rest) = dotted.split_once('.').unwrap_or((dotted, ""));
        let target = self.lookup(Some(module), head, REEXPORT_DEPTH);
        if rest.is_empty() {
            target
        } else {
            format!("{target}.{rest}")
        }
    }

    fn lookup(&self, module: Option<usize>, name: &str, depth: u8) -> String {
        let Some(module) = module else {
            return name.to_owned();
        };
        let module_name = self.modules[module].name.as_str();
        let local = if module_name.is_empty() {
            name.to_owned()
        } else {
            Self::qualify(module_name, name)
        };
        if self.is_declared(&local) {
            return local;
        }
        let Some(imported) = self.imports[module].get(name) else {
            return name.to_owned();
        };
        if depth == 0 {
            return imported.clone();
        }
        let (origin, original) = imported.rsplit_once('.').unwrap_or(("", imported));
        match self.module_named(origin) {
            Some(owner) => self.lookup(Some(owner), original, depth - 1),
            None => imported.clone(),
        }
    }

    /// Find a project module by name, tolerating a root above or below the import root.
    fn module_named(&self, dotted: &str) -> Option<usize> {
        if let Some(index) = self.module_index.get(dotted) {
            return Some(*index);
        }
        if let Some(known) = self.loose_modules.borrow().get(dotted) {
            return *known;
        }
        let found = self.modules.iter().position(|module| {
            let name = module.name.as_str();
            !name.is_empty()
                && (dotted
                    .strip_suffix(name)
                    .is_some_and(|rest| rest.ends_with('.'))
                    || name
                        .strip_suffix(dotted)
                        .is_some_and(|rest| rest.ends_with('.')))
        });
        self.loose_modules
            .borrow_mut()
            .insert(dotted.to_owned(), found);
        found
    }

    fn declared(&self, target: &str) -> Option<String> {
        if self.is_declared(target) {
            return Some(target.to_owned());
        }
        let (origin, name) = target.rsplit_once('.')?;
        let owner = self.module_named(origin)?;
        let candidate = self.lookup(Some(owner), name, REEXPORT_DEPTH);
        self.is_declared(&candidate).then_some(candidate)
    }

    /// Resolve a name, dotted attribute, or subscripted or called form of one.
    pub fn resolve_expression(&self, module: usize, node: &Expr) -> Option<String> {
        dotted_name(node).map(|dotted| self.resolve(module, &dotted))
    }
}

/// Return `a.b.c` for a name, attribute chain, `X[...]`, or `X(...)`.
pub fn dotted_name(node: &Expr) -> Option<String> {
    match node {
        Expr::Name(name) => Some(name.id.as_str().to_owned()),
        Expr::Attribute(attribute) => dotted_name(&attribute.value)
            .map(|prefix| format!("{prefix}.{}", attribute.attr.as_str())),
        Expr::Subscript(subscript) => dotted_name(&subscript.value),
        Expr::Call(call) => dotted_name(&call.func),
        _ => None,
    }
}
