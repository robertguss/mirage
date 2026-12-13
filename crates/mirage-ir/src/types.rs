use mirage_core::bounds::{FIELDS_MAX, VARIANTS_MAX};
use mirage_core::json::JsonVal;
use std::collections::{BTreeMap, BTreeSet};

#[derive(Debug, Clone, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub enum Ty {
    Int,
    Bool,
    Str,
    Bytes,
    Budget,
    Option(Box<Ty>),
    Result(Box<Ty>, Box<Ty>),
    List(Box<Ty>),
    Map(Box<Ty>, Box<Ty>),
    Trusted(Box<Ty>),
    Untrusted(Box<Ty>),
    Pii(Box<Ty>),
    Record(String),
    Enum(String),
}

impl Ty {
    pub fn canonical_str(&self) -> String {
        match self {
            Self::Int => "Int".to_string(),
            Self::Bool => "Bool".to_string(),
            Self::Str => "Str".to_string(),
            Self::Bytes => "Bytes".to_string(),
            Self::Budget => "Budget".to_string(),
            Self::Option(inner) => format!("Option<{}>", inner.canonical_str()),
            Self::Result(ok, err) => {
                format!("Result<{}, {}>", ok.canonical_str(), err.canonical_str())
            }
            Self::List(inner) => format!("List<{}>", inner.canonical_str()),
            Self::Map(k, v) => format!("Map<{}, {}>", k.canonical_str(), v.canonical_str()),
            Self::Trusted(inner) => format!("Trusted<{}>", inner.canonical_str()),
            Self::Untrusted(inner) => format!("Untrusted<{}>", inner.canonical_str()),
            Self::Pii(inner) => format!("Pii<{}>", inner.canonical_str()),
            Self::Record(name) | Self::Enum(name) => name.clone(),
        }
    }

    pub fn contains_budget(&self, schema: &Schema) -> bool {
        let mut seen = BTreeSet::new();
        self.contains_budget_walk(schema, &mut seen)
    }

    fn contains_budget_walk(&self, schema: &Schema, seen: &mut BTreeSet<String>) -> bool {
        match self {
            Self::Budget => true,
            Self::Result(a, b) | Self::Map(a, b) => {
                a.contains_budget_walk(schema, seen) || b.contains_budget_walk(schema, seen)
            }
            Self::Option(a)
            | Self::List(a)
            | Self::Trusted(a)
            | Self::Untrusted(a)
            | Self::Pii(a) => a.contains_budget_walk(schema, seen),
            Self::Record(name) => {
                if !seen.insert(name.clone()) {
                    return false;
                }
                schema.records.get(name).is_some_and(|r| {
                    r.fields
                        .iter()
                        .any(|(_, t)| t.contains_budget_walk(schema, seen))
                })
            }
            _ => false,
        }
    }

    pub fn contains_pii(&self, schema: &Schema) -> bool {
        let mut seen = BTreeSet::new();
        self.contains_pii_walk(schema, &mut seen)
    }

    fn contains_pii_walk(&self, schema: &Schema, seen: &mut BTreeSet<String>) -> bool {
        match self {
            Self::Pii(_) => true,
            Self::Result(a, b) | Self::Map(a, b) => {
                a.contains_pii_walk(schema, seen) || b.contains_pii_walk(schema, seen)
            }
            Self::Option(a) | Self::List(a) | Self::Trusted(a) | Self::Untrusted(a) => {
                a.contains_pii_walk(schema, seen)
            }
            Self::Record(name) => {
                if !seen.insert(name.clone()) {
                    return false;
                }
                schema.records.get(name).is_some_and(|r| {
                    r.fields
                        .iter()
                        .any(|(_, t)| t.contains_pii_walk(schema, seen))
                })
            }
            _ => false,
        }
    }

    pub fn contains_untrusted(&self, schema: &Schema) -> bool {
        let mut seen = BTreeSet::new();
        self.contains_untrusted_walk(schema, &mut seen)
    }

    fn contains_untrusted_walk(&self, schema: &Schema, seen: &mut BTreeSet<String>) -> bool {
        match self {
            Self::Untrusted(_) => true,
            Self::Result(a, b) | Self::Map(a, b) => {
                a.contains_untrusted_walk(schema, seen) || b.contains_untrusted_walk(schema, seen)
            }
            Self::Option(a) | Self::List(a) | Self::Trusted(a) | Self::Pii(a) => {
                a.contains_untrusted_walk(schema, seen)
            }
            Self::Record(name) => {
                if !seen.insert(name.clone()) {
                    return false;
                }
                schema.records.get(name).is_some_and(|r| {
                    r.fields
                        .iter()
                        .any(|(_, t)| t.contains_untrusted_walk(schema, seen))
                })
            }
            _ => false,
        }
    }

    pub fn contains_trusted(&self, schema: &Schema) -> bool {
        let mut seen = BTreeSet::new();
        self.contains_trusted_walk(schema, &mut seen)
    }

    fn contains_trusted_walk(&self, schema: &Schema, seen: &mut BTreeSet<String>) -> bool {
        match self {
            Self::Trusted(_) => true,
            Self::Result(a, b) | Self::Map(a, b) => {
                a.contains_trusted_walk(schema, seen) || b.contains_trusted_walk(schema, seen)
            }
            Self::Option(a) | Self::List(a) | Self::Untrusted(a) | Self::Pii(a) => {
                a.contains_trusted_walk(schema, seen)
            }
            Self::Record(name) => {
                if !seen.insert(name.clone()) {
                    return false;
                }
                schema.records.get(name).is_some_and(|r| {
                    r.fields
                        .iter()
                        .any(|(_, t)| t.contains_trusted_walk(schema, seen))
                })
            }
            _ => false,
        }
    }

    pub fn collect_named_refs(&self, out: &mut BTreeSet<String>) {
        match self {
            Self::Record(n) | Self::Enum(n) => {
                out.insert(n.clone());
            }
            Self::Result(a, b) | Self::Map(a, b) => {
                a.collect_named_refs(out);
                b.collect_named_refs(out);
            }
            Self::Option(a)
            | Self::List(a)
            | Self::Trusted(a)
            | Self::Untrusted(a)
            | Self::Pii(a) => {
                a.collect_named_refs(out);
            }
            _ => {}
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct RecordDef {
    pub name: String,
    pub fields: Vec<(String, Ty)>,
    pub field_bounds: BTreeMap<String, (i64, i64)>,
}

impl RecordDef {
    pub fn new(name: impl Into<String>, fields: Vec<(String, Ty)>) -> Self {
        Self::with_bounds(name, fields, BTreeMap::new())
    }

    pub fn with_bounds(
        name: impl Into<String>,
        fields: Vec<(String, Ty)>,
        field_bounds: BTreeMap<String, (i64, i64)>,
    ) -> Self {
        let n = name.into();
        assert!(!n.is_empty());
        assert!(fields.len() <= FIELDS_MAX);
        for (fname, (lo, hi)) in &field_bounds {
            assert!(lo <= hi);
            assert!(
                fields
                    .iter()
                    .any(|(k, t)| k == fname && matches!(t, Ty::Int))
            );
        }
        Self {
            name: n,
            fields,
            field_bounds,
        }
    }

    pub fn field_ty(&self, field: &str) -> Option<&Ty> {
        self.fields.iter().find(|(k, _)| k == field).map(|(_, t)| t)
    }

    pub fn field_bound(&self, field: &str) -> Option<(i64, i64)> {
        self.field_bounds.get(field).copied()
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct EnumDef {
    pub name: String,
    pub variants: Vec<String>,
}

impl EnumDef {
    pub fn new(name: impl Into<String>, variants: Vec<String>) -> Self {
        let n = name.into();
        assert!(!n.is_empty());
        assert!(!variants.is_empty());
        assert!(variants.len() <= VARIANTS_MAX);
        Self { name: n, variants }
    }

    pub fn has_variant(&self, v: &str) -> bool {
        self.variants.iter().any(|x| x == v)
    }
}

#[derive(Debug, Clone, Default, PartialEq, Eq)]
pub struct Schema {
    pub records: BTreeMap<String, RecordDef>,
    pub enums: BTreeMap<String, EnumDef>,
}

impl Schema {
    pub fn add_record(&mut self, rec: RecordDef) {
        self.records.insert(rec.name.clone(), rec);
    }

    pub fn add_enum(&mut self, en: EnumDef) {
        self.enums.insert(en.name.clone(), en);
    }

    pub fn minimal_scope(&self, root_types: &[Ty]) -> Schema {
        let mut queue: Vec<String> = Vec::new();
        let mut visited: BTreeSet<String> = BTreeSet::new();
        for t in root_types {
            let mut refs = BTreeSet::new();
            t.collect_named_refs(&mut refs);
            for r in refs {
                if visited.insert(r.clone()) {
                    queue.push(r);
                }
            }
        }
        let mut out = Schema::default();
        while let Some(name) = queue.pop() {
            if let Some(rec) = self.records.get(&name) {
                for (_, fty) in &rec.fields {
                    let mut refs = BTreeSet::new();
                    fty.collect_named_refs(&mut refs);
                    for r in refs {
                        if visited.insert(r.clone()) {
                            queue.push(r);
                        }
                    }
                }
                out.add_record(rec.clone());
            } else if let Some(en) = self.enums.get(&name) {
                out.add_enum(en.clone());
            }
        }
        out
    }

    pub fn render_r4(&self) -> String {
        let mut lines = Vec::new();
        for en in self.enums.values() {
            lines.push(format!("enum {} {{ {} }}", en.name, en.variants.join(", ")));
        }
        for rec in self.records.values() {
            let fields: Vec<String> = rec
                .fields
                .iter()
                .map(|(k, t)| match rec.field_bounds.get(k) {
                    Some((lo, hi)) => format!("{k}: Int[{lo}..={hi}]"),
                    None => format!("{k}: {}", t.canonical_str()),
                })
                .collect();
            lines.push(format!("record {} {{ {} }}", rec.name, fields.join(", ")));
        }
        lines.join("\n")
    }

    pub fn to_json(&self) -> JsonVal {
        let mut recs = BTreeMap::new();
        for (name, rec) in &self.records {
            let fs: Vec<JsonVal> = rec
                .fields
                .iter()
                .map(|(k, t)| {
                    let mut pairs = vec![
                        ("name", JsonVal::Str(k.clone())),
                        ("ty", JsonVal::Str(t.canonical_str())),
                    ];
                    if let Some((lo, hi)) = rec.field_bounds.get(k) {
                        pairs.push((
                            "bounds",
                            JsonVal::Arr(vec![JsonVal::Int(*lo), JsonVal::Int(*hi)]),
                        ));
                    }
                    JsonVal::obj(pairs)
                })
                .collect();
            recs.insert(name.clone(), JsonVal::Arr(fs));
        }
        let mut ens = BTreeMap::new();
        for (name, en) in &self.enums {
            let vs: Vec<JsonVal> = en
                .variants
                .iter()
                .map(|v| JsonVal::Str(v.clone()))
                .collect();
            ens.insert(name.clone(), JsonVal::Arr(vs));
        }
        JsonVal::obj(vec![
            ("records", JsonVal::Obj(recs)),
            ("enums", JsonVal::Obj(ens)),
        ])
    }
}
