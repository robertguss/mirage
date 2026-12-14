use mirage_core::bounds::LOOP_FUEL_HARD_MAX;
use mirage_core::error::MirageError;
use mirage_core::json::JsonVal;
use mirage_ir::ir::{BinOp, BuiltinOp, CanonicalBrick, IrExpr, IrKind, MatchPatIr, UnOp};
use mirage_ir::types::{Schema, Ty};
use std::collections::BTreeMap;

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Value {
    Int(i64),
    Bool(bool),
    Str(String),
    Bytes(Vec<u8>),
    Budget(i64),
    List(Vec<Value>),
    Map(BTreeMap<String, Value>),
    Record {
        name: String,
        fields: BTreeMap<String, Value>,
    },
    Enum {
        name: String,
        variant: String,
    },
    OptionSome(Box<Value>),
    OptionNone,
    ResultOk(Box<Value>),
    ResultErr(Box<Value>),
}

impl Value {
    fn integer(&self) -> Option<i64> {
        match self {
            Self::Int(n) | Self::Budget(n) => Some(*n),
            _ => None,
        }
    }

    pub fn as_i64(&self) -> Result<i64, MirageError> {
        self.integer()
            .ok_or_else(|| MirageError::new("E001_RUNTIME_TYPE", "Expected Int value"))
    }

    pub fn as_bool(&self) -> Result<bool, MirageError> {
        match self {
            Self::Bool(b) => Ok(*b),
            _ => Err(MirageError::new("E001_RUNTIME_TYPE", "Expected Bool value")),
        }
    }

    pub fn as_str(&self) -> Result<&str, MirageError> {
        match self {
            Self::Str(s) => Ok(s.as_str()),
            _ => Err(MirageError::new("E001_RUNTIME_TYPE", "Expected Str value")),
        }
    }

    pub fn to_json(&self) -> JsonVal {
        match self {
            Self::Int(n) | Self::Budget(n) => JsonVal::Int(*n),
            Self::Bool(b) => JsonVal::Bool(*b),
            Self::Str(s) => JsonVal::Str(s.clone()),
            Self::Bytes(bs) => JsonVal::Str(String::from_utf8_lossy(bs).to_string()),
            Self::List(xs) => JsonVal::Arr(xs.iter().map(Value::to_json).collect()),
            Self::Map(m) => {
                let mut out = BTreeMap::new();
                for (k, v) in m {
                    out.insert(k.clone(), v.to_json());
                }
                JsonVal::Obj(out)
            }
            Self::Record { fields, .. } => {
                let mut out = BTreeMap::new();
                for (k, v) in fields {
                    out.insert(k.clone(), v.to_json());
                }
                JsonVal::Obj(out)
            }
            Self::Enum { variant, .. } => JsonVal::Str(variant.clone()),
            Self::OptionSome(v) => JsonVal::obj(vec![("some", v.to_json())]),
            Self::OptionNone => JsonVal::Null,
            Self::ResultOk(v) => JsonVal::obj(vec![("ok", v.to_json())]),
            Self::ResultErr(e) => JsonVal::obj(vec![("err", e.to_json())]),
        }
    }

    pub fn from_json(jv: &JsonVal, ty: &Ty, schema: &Schema) -> Result<Self, MirageError> {
        match ty {
            Ty::Int => Ok(Self::Int(jv.as_i64().ok_or_else(|| {
                MirageError::new("E002_JSON_DECODE", "Expected Int")
            })?)),
            Ty::Budget => Ok(Self::Budget(jv.as_i64().ok_or_else(|| {
                MirageError::new("E002_JSON_DECODE", "Expected Budget Int")
            })?)),
            Ty::Bool => Ok(Self::Bool(jv.as_bool().ok_or_else(|| {
                MirageError::new("E002_JSON_DECODE", "Expected Bool")
            })?)),
            Ty::Str => Ok(Self::Str(
                jv.as_str()
                    .ok_or_else(|| MirageError::new("E002_JSON_DECODE", "Expected Str"))?
                    .to_string(),
            )),
            Ty::Bytes => Ok(Self::Bytes(
                jv.as_str()
                    .ok_or_else(|| MirageError::new("E002_JSON_DECODE", "Expected Bytes Str"))?
                    .as_bytes()
                    .to_vec(),
            )),
            Ty::Trusted(inner) | Ty::Untrusted(inner) | Ty::Pii(inner) => {
                Self::from_json(jv, inner, schema)
            }
            Ty::List(el) => decode_list_json(jv, el, schema),
            Ty::Map(key_ty, val_ty) => decode_map_json(jv, key_ty, val_ty, schema),
            Ty::Enum(ename) => {
                let variant = jv
                    .as_str()
                    .ok_or_else(|| MirageError::new("E002_JSON_DECODE", "Expected Enum string"))?
                    .to_string();
                Ok(Self::Enum {
                    name: ename.clone(),
                    variant,
                })
            }
            Ty::Record(rname) => decode_record_json(jv, rname, schema),
            Ty::Option(inner) => decode_option_json(jv, inner, schema),
            Ty::Result(ok_t, err_t) => decode_result_json(jv, ok_t, err_t, schema),
        }
    }
}

fn decode_list_json(jv: &JsonVal, el: &Ty, schema: &Schema) -> Result<Value, MirageError> {
    let arr = jv
        .as_arr()
        .ok_or_else(|| MirageError::new("E002_JSON_DECODE", "Expected List array"))?;
    let mut out = Vec::with_capacity(arr.len());
    for item in arr {
        out.push(Value::from_json(item, el, schema)?);
    }
    Ok(Value::List(out))
}

fn decode_map_json(
    jv: &JsonVal,
    key_ty: &Ty,
    val_ty: &Ty,
    schema: &Schema,
) -> Result<Value, MirageError> {
    let obj = jv
        .as_obj()
        .ok_or_else(|| MirageError::new("E002_JSON_DECODE", "Expected Map object"))?;
    let mut out = BTreeMap::new();
    for (k, v) in obj {
        if *key_ty == Ty::Int && integer_map_key(k).is_none() {
            return Err(MirageError::new(
                "E002_JSON_DECODE",
                "Expected a canonical signed 64-bit decimal map key",
            ));
        }
        out.insert(k.clone(), Value::from_json(v, val_ty, schema)?);
    }
    Ok(Value::Map(out))
}

fn decode_option_json(jv: &JsonVal, inner: &Ty, schema: &Schema) -> Result<Value, MirageError> {
    match jv {
        JsonVal::Null => Ok(Value::OptionNone),
        other => {
            if let Some(sv) = other.get("some") {
                Ok(Value::OptionSome(Box::new(Value::from_json(
                    sv, inner, schema,
                )?)))
            } else if !matches!(inner, Ty::Option(_)) {
                Ok(Value::OptionSome(Box::new(Value::from_json(
                    other, inner, schema,
                )?)))
            } else {
                Err(MirageError::new(
                    "E002_JSON_DECODE",
                    "Nested Option JSON needs null or 'some'",
                ))
            }
        }
    }
}

fn decode_result_json(
    jv: &JsonVal,
    ok_t: &Ty,
    err_t: &Ty,
    schema: &Schema,
) -> Result<Value, MirageError> {
    if let Some(ov) = jv.get("ok") {
        Ok(Value::ResultOk(Box::new(Value::from_json(
            ov, ok_t, schema,
        )?)))
    } else if let Some(ev) = jv.get("err") {
        Ok(Value::ResultErr(Box::new(Value::from_json(
            ev, err_t, schema,
        )?)))
    } else {
        Err(MirageError::new(
            "E002_JSON_DECODE",
            "Result JSON needs 'ok' or 'err'",
        ))
    }
}

fn decode_record_json(jv: &JsonVal, rname: &str, schema: &Schema) -> Result<Value, MirageError> {
    let rdef = schema
        .records
        .get(rname)
        .ok_or_else(|| MirageError::new("E002_JSON_DECODE", format!("Unknown record {rname}")))?;
    let obj = jv.as_obj().ok_or_else(|| {
        MirageError::new("E002_JSON_DECODE", format!("Expected object for {rname}"))
    })?;
    let mut fields = BTreeMap::new();
    for (fname, fty) in &rdef.fields {
        let fval = obj.get(fname).ok_or_else(|| {
            MirageError::new("E002_JSON_DECODE", format!("Missing field {rname}.{fname}"))
        })?;
        let decoded = Value::from_json(fval, fty, schema)?;
        if let Some((lo, hi)) = rdef.field_bound(fname) {
            let n = decoded.as_i64()?;
            if n < lo || n > hi {
                return Err(MirageError::new(
                    "E011_FIELD_RANGE",
                    format!("Field '{rname}.{fname}' value {n} outside [{lo}..={hi}]"),
                ));
            }
        }
        fields.insert(fname.clone(), decoded);
    }
    Ok(Value::Record {
        name: rname.to_string(),
        fields,
    })
}

struct Evaluator<'a, V = Value> {
    bricks_by_hash: &'a BTreeMap<String, &'a CanonicalBrick>,
    env: Vec<V>,
    fuel_used: u64,
    contracts: ContractMode,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum ContractMode {
    Unchecked,
    Callees,
    All,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum ContractPhase {
    Requires,
    Ensures,
}

fn loop_range(lo: i64, hi: i64, fuel_max: i64) -> Result<std::ops::Range<i64>, i64> {
    let cap = fuel_max.min(LOOP_FUEL_HARD_MAX);
    match hi.checked_sub(lo) {
        Some(span) if span >= 0 && span <= cap => Ok(lo..hi),
        _ => Err(cap),
    }
}

fn eval_logic<E>(
    op: BinOp,
    left: bool,
    right: impl FnOnce() -> Result<bool, E>,
) -> Result<bool, E> {
    match op {
        BinOp::And if !left => Ok(false),
        BinOp::Or if left => Ok(true),
        BinOp::And | BinOp::Or => right(),
        _ => unreachable!(),
    }
}

#[derive(Debug, PartialEq, Eq)]
enum ArithmeticError {
    Overflow(&'static str),
    Zero(&'static str),
    Type,
}

impl ArithmeticError {
    fn into_mirage(self) -> MirageError {
        match self {
            Self::Overflow(message) => MirageError::new("E003_OVERFLOW", message),
            Self::Zero(message) => MirageError::new("E006_DIV_ZERO", message),
            Self::Type => MirageError::new("E001_RUNTIME_TYPE", "Expected Int value"),
        }
    }
}

fn arithmetic(op: BinOp, left: Option<i64>, right: Option<i64>) -> Result<i64, ArithmeticError> {
    use ArithmeticError::{Overflow, Type, Zero};
    match (op, right) {
        (BinOp::Div, Some(0)) => return Err(Zero("Division by zero")),
        (BinOp::Mod, Some(0)) => return Err(Zero("Modulo by zero")),
        _ => {}
    }
    let (a, b) = (left.ok_or(Type)?, right.ok_or(Type)?);
    match op {
        BinOp::Add => a.checked_add(b).ok_or(Overflow("Add overflow")),
        BinOp::Sub => a.checked_sub(b).ok_or(Overflow("Sub overflow")),
        BinOp::Mul => a.checked_mul(b).ok_or(Overflow("Mul overflow")),
        BinOp::Div => a.checked_div(b).ok_or(Overflow("Div overflow")),
        BinOp::Mod => a.checked_rem(b).ok_or(Overflow("Mod overflow")),
        _ => unreachable!(),
    }
}

impl<V> Evaluator<'_, V> {
    fn call<T, C, E>(
        &mut self,
        args: &[T],
        eval: impl Fn(&mut Self, &T) -> Result<V, E>,
        resolve: impl FnOnce() -> Result<C, E>,
        invoke: impl FnOnce(&mut Self, C) -> Result<V, E>,
    ) -> Result<V, E> {
        let mut values = Vec::with_capacity(args.len());
        for arg in args {
            values.push(eval(self, arg)?);
        }
        let callee = resolve()?;
        self.call_frame(values, |child| invoke(child, callee))
    }

    fn call_frame<R>(&mut self, args: Vec<V>, run: impl FnOnce(&mut Self) -> R) -> R {
        let mut child = Self {
            bricks_by_hash: self.bricks_by_hash,
            env: args,
            fuel_used: 0,
            contracts: match self.contracts {
                ContractMode::Unchecked => ContractMode::Unchecked,
                ContractMode::Callees | ContractMode::All => ContractMode::All,
            },
        };
        let result = run(&mut child);
        self.charge(child.fuel_used);
        result
    }

    fn clauses<T, E>(
        &mut self,
        terms: &[T],
        test: impl Fn(&mut Self, &T) -> Result<bool, E>,
    ) -> Result<bool, E> {
        let saved = self.fuel_used;
        for term in terms {
            let verdict = test(self, term);
            self.fuel_used = saved;
            if !verdict? {
                return Ok(false);
            }
        }
        Ok(true)
    }

    fn invoke<T, E>(
        &mut self,
        requires: &[T],
        ensures: &[T],
        test: impl Fn(&mut Self, &T) -> Result<bool, E>,
        body: impl FnOnce(&mut Self) -> Result<V, E>,
        reject: impl Fn(ContractPhase) -> E,
    ) -> Result<V, E>
    where
        V: Clone,
    {
        if self.contracts != ContractMode::All {
            return body(self);
        }
        if !self.clauses(requires, &test)? {
            return Err(reject(ContractPhase::Requires));
        }
        let result = body(self)?;
        if !ensures.is_empty()
            && !self.with_binding(result.clone(), |ev| ev.clauses(ensures, test))?
        {
            return Err(reject(ContractPhase::Ensures));
        }
        Ok(result)
    }

    fn charge(&mut self, amount: u64) {
        self.fuel_used = self.fuel_used.saturating_add(amount);
    }

    fn binding(&self, idx: usize) -> &V {
        assert!(idx < self.env.len());
        &self.env[self.env.len() - 1 - idx]
    }

    fn with_binding<R>(&mut self, value: V, body: impl FnOnce(&mut Self) -> R) -> R {
        self.env.push(value);
        let result = body(self);
        self.env.pop();
        result
    }

    fn branch<T, R>(
        &mut self,
        cond: bool,
        yes: &T,
        no: &T,
        eval: impl FnOnce(&mut Self, &T) -> R,
    ) -> R {
        eval(self, if cond { yes } else { no })
    }
}

impl<'a> Evaluator<'a> {
    fn eval_field_access(&mut self, base: &IrExpr, field: &str) -> Result<Value, MirageError> {
        match self.eval(base)? {
            Value::Record { mut fields, .. } => fields
                .remove(field)
                .ok_or_else(|| MirageError::new("E004_FIELD", format!("Missing field {field}"))),
            _ => Err(MirageError::new(
                "E001_RUNTIME_TYPE",
                "Field access on non-record",
            )),
        }
    }

    fn eval(&mut self, expr: &IrExpr) -> Result<Value, MirageError> {
        self.charge(1);
        match &expr.kind {
            IrKind::IntLit(n) => Ok(Value::Int(*n)),
            IrKind::BoolLit(b) => Ok(Value::Bool(*b)),
            IrKind::StrLit(s) => Ok(Value::Str(s.clone())),
            IrKind::BytesLit(bs) => Ok(Value::Bytes(bs.clone())),
            IrKind::Var(idx) => Ok(self.binding(*idx).clone()),
            IrKind::Unary { op, expr: sub } => {
                let v = self.eval(sub)?;
                match op {
                    UnOp::Neg => Ok(Value::Int(v.as_i64()?.checked_neg().ok_or_else(|| {
                        MirageError::new("E003_OVERFLOW", "Integer negation overflow")
                    })?)),
                    UnOp::Not => Ok(Value::Bool(!v.as_bool()?)),
                }
            }
            IrKind::Binary { op, left, right } => self.eval_binary(*op, left, right),
            IrKind::Let { value, body } => {
                let v = self.eval(value)?;
                self.with_binding(v, |ev| ev.eval(body))
            }
            IrKind::If {
                cond,
                then_br,
                else_br,
            } => {
                let choice = self.eval(cond)?.as_bool()?;
                self.branch(choice, then_br.as_ref(), else_br.as_ref(), Self::eval)
            }
            IrKind::Match { scrutinee, arms } => self.eval_match(scrutinee, arms),
            IrKind::ForFold {
                start,
                end,
                fuel_max,
                init,
                step,
            } => self.eval_for(start, end, *fuel_max, init, step),
            IrKind::RecordLit { name, fields } => {
                let mut m = BTreeMap::new();
                for (fname, fexpr) in fields {
                    m.insert(fname.clone(), self.eval(fexpr)?);
                }
                Ok(Value::Record {
                    name: name.clone(),
                    fields: m,
                })
            }
            IrKind::FieldAccess { base, field } => self.eval_field_access(base, field),
            IrKind::EnumLit { enum_name, variant } => Ok(Value::Enum {
                name: enum_name.clone(),
                variant: variant.clone(),
            }),
            IrKind::ResultOk(inner) => Ok(Value::ResultOk(Box::new(self.eval(inner)?))),
            IrKind::ResultErr(inner) => Ok(Value::ResultErr(Box::new(self.eval(inner)?))),
            IrKind::OptionSome(inner) => Ok(Value::OptionSome(Box::new(self.eval(inner)?))),
            IrKind::OptionNone => Ok(Value::OptionNone),
            IrKind::Builtin { op, args } => self.eval_builtin(*op, args),
            IrKind::CallBrick {
                callee_hash, args, ..
            } => self.eval_call_brick(callee_hash, args),
            IrKind::Hole { name } => Err(MirageError::new(
                "H001_UNFILLED_HOLE",
                format!("Cannot evaluate unfilled hole ?{name}"),
            )),
        }
    }

    fn eval_call_brick(
        &mut self,
        callee_hash: &str,
        args: &[IrExpr],
    ) -> Result<Value, MirageError> {
        let index = self.bricks_by_hash;
        self.call(
            args,
            Self::eval,
            || {
                index.get(callee_hash).copied().ok_or_else(|| {
                    MirageError::new(
                        "E005_CALLEE_MISSING",
                        format!("Missing callee hash {callee_hash}"),
                    )
                })
            },
            Self::eval_brick_body,
        )
    }

    fn eval_clause(&mut self, expr: &IrExpr) -> Result<bool, MirageError> {
        self.eval(expr)?.as_bool()
    }

    fn eval_brick_body(&mut self, brick: &CanonicalBrick) -> Result<Value, MirageError> {
        if self.env.len() != brick.param_types.len() {
            return Err(MirageError::new(
                "T011_ARITY",
                format!("Wrong argument count for '{}'", brick.name),
            ));
        }
        self.invoke(
            &brick.contract.requires,
            &brick.contract.ensures,
            Self::eval_clause,
            |ev| ev.eval(&brick.body),
            |phase| match phase {
                ContractPhase::Requires => MirageError::new(
                    "E012_REQUIRES_FAILED",
                    format!("Precondition failed for '{}'", brick.name),
                ),
                ContractPhase::Ensures => MirageError::new(
                    "E013_ENSURES_FAILED",
                    format!("Postcondition failed for '{}'", brick.name),
                ),
            },
        )
    }

    fn eval_binary(
        &mut self,
        op: BinOp,
        left: &IrExpr,
        right: &IrExpr,
    ) -> Result<Value, MirageError> {
        if matches!(op, BinOp::And | BinOp::Or) {
            let lv = self.eval(left)?.as_bool()?;
            return eval_logic(op, lv, || self.eval(right)?.as_bool()).map(Value::Bool);
        }
        let lv = self.eval(left)?;
        let rv = self.eval(right)?;
        match op {
            BinOp::Add | BinOp::Sub | BinOp::Mul | BinOp::Div | BinOp::Mod => {
                arithmetic(op, lv.integer(), rv.integer())
                    .map(Value::Int)
                    .map_err(ArithmeticError::into_mirage)
            }
            BinOp::Eq => Ok(Value::Bool(lv == rv)),
            BinOp::Ne => Ok(Value::Bool(lv != rv)),
            BinOp::Lt => Ok(Value::Bool(lv.as_i64()? < rv.as_i64()?)),
            BinOp::Le => Ok(Value::Bool(lv.as_i64()? <= rv.as_i64()?)),
            BinOp::Gt => Ok(Value::Bool(lv.as_i64()? > rv.as_i64()?)),
            BinOp::Ge => Ok(Value::Bool(lv.as_i64()? >= rv.as_i64()?)),
            BinOp::And | BinOp::Or => unreachable!(),
        }
    }

    fn eval_match(
        &mut self,
        scrutinee: &IrExpr,
        arms: &[mirage_ir::ir::MatchArmIr],
    ) -> Result<Value, MirageError> {
        let sv = self.eval(scrutinee)?;
        for arm in arms {
            match (&arm.pat, &sv) {
                (MatchPatIr::EnumVariant { variant, .. }, Value::Enum { variant: got, .. })
                    if variant == got =>
                {
                    return self.eval(&arm.body);
                }
                (MatchPatIr::Ok, Value::ResultOk(inner))
                | (MatchPatIr::Err, Value::ResultErr(inner))
                | (MatchPatIr::Some, Value::OptionSome(inner)) => {
                    return self.with_binding((**inner).clone(), |ev| ev.eval(&arm.body));
                }
                (MatchPatIr::None, Value::OptionNone) => {
                    return self.eval(&arm.body);
                }
                _ => {}
            }
        }
        Err(MirageError::new(
            "E007_MATCH_FAIL",
            "No match arm matched value",
        ))
    }

    fn eval_for(
        &mut self,
        start: &IrExpr,
        end: &IrExpr,
        fuel_max: i64,
        init: &IrExpr,
        step: &IrExpr,
    ) -> Result<Value, MirageError> {
        let lo = self.eval(start)?.as_i64()?;
        let hi = self.eval(end)?.as_i64()?;
        let range = loop_range(lo, hi, fuel_max).map_err(|cap| {
            MirageError::new(
                "E008_FUEL_EXCEEDED",
                format!("Loop range {lo}..{hi} exceeds cap {cap}"),
            )
        })?;
        let mut acc = self.eval(init)?;
        for idx in range {
            acc = self.with_binding(Value::Int(idx), |ev| {
                ev.with_binding(acc, |ev| ev.eval(step))
            })?;
        }
        Ok(acc)
    }

    fn eval_builtin(&mut self, op: BuiltinOp, args: &[IrExpr]) -> Result<Value, MirageError> {
        let mut vals = Vec::with_capacity(args.len());
        for a in args {
            vals.push(self.eval(a)?);
        }
        match op {
            BuiltinOp::BytesLen
            | BuiltinOp::BytesGet
            | BuiltinOp::BytesEq
            | BuiltinOp::StrLen
            | BuiltinOp::StrEq
            | BuiltinOp::StrConcat
            | BuiltinOp::StrContains
            | BuiltinOp::StrStartsWith
            | BuiltinOp::StrEndsWith
            | BuiltinOp::IntMin
            | BuiltinOp::IntMax
            | BuiltinOp::IntClamp
            | BuiltinOp::SanitizeIntRange
            | BuiltinOp::OptionIsSome
            | BuiltinOp::OptionUnwrapOr => eval_scalar_builtin(op, vals),
            BuiltinOp::MapKeys => {
                let keys = eval_map_keys(&vals[0], &args[0].ty)?;
                self.charge(keys.len() as u64 + 1);
                Ok(Value::List(keys))
            }
            BuiltinOp::ListEmpty
            | BuiltinOp::ListLen
            | BuiltinOp::ListGet
            | BuiltinOp::ListGetOpt
            | BuiltinOp::ListPush
            | BuiltinOp::ListContains
            | BuiltinOp::MapEmpty
            | BuiltinOp::MapLen
            | BuiltinOp::MapContains
            | BuiltinOp::MapGet
            | BuiltinOp::MapLookup
            | BuiltinOp::MapPut => {
                let (res, cost) = eval_collection_builtin(op, vals)?;
                self.charge(cost);
                Ok(res)
            }
            _ => eval_security_builtin(op, vals),
        }
    }
}

fn eval_scalar_builtin(op: BuiltinOp, mut vals: Vec<Value>) -> Result<Value, MirageError> {
    match op {
        BuiltinOp::BytesLen => match &vals[0] {
            Value::Bytes(bs) => Ok(Value::Int(bs.len() as i64)),
            _ => Err(MirageError::new(
                "E001_RUNTIME_TYPE",
                "bytes_len requires Bytes",
            )),
        },
        BuiltinOp::BytesGet => match &vals[0] {
            Value::Bytes(bs) => {
                let u = usize::try_from(vals[1].as_i64()?)
                    .ok()
                    .filter(|idx| *idx < bs.len())
                    .ok_or_else(|| MirageError::new("E009_BOUNDS", "bytes_get out of bounds"))?;
                Ok(Value::Int(i64::from(bs[u])))
            }
            _ => Err(MirageError::new(
                "E001_RUNTIME_TYPE",
                "bytes_get requires Bytes",
            )),
        },
        BuiltinOp::BytesEq => Ok(Value::Bool(vals[0] == vals[1])),
        BuiltinOp::StrLen => Ok(Value::Int(utf8_len(vals[0].as_str()?))),
        BuiltinOp::StrEq => Ok(Value::Bool(vals[0].as_str()? == vals[1].as_str()?)),
        BuiltinOp::StrConcat => Ok(Value::Str(format!(
            "{}{}",
            vals[0].as_str()?,
            vals[1].as_str()?
        ))),
        BuiltinOp::StrContains => Ok(Value::Bool(vals[0].as_str()?.contains(vals[1].as_str()?))),
        BuiltinOp::StrStartsWith => Ok(Value::Bool(
            vals[0].as_str()?.starts_with(vals[1].as_str()?),
        )),
        BuiltinOp::StrEndsWith => Ok(Value::Bool(vals[0].as_str()?.ends_with(vals[1].as_str()?))),
        BuiltinOp::IntMin => Ok(Value::Int(vals[0].as_i64()?.min(vals[1].as_i64()?))),
        BuiltinOp::IntMax => Ok(Value::Int(vals[0].as_i64()?.max(vals[1].as_i64()?))),
        BuiltinOp::IntClamp | BuiltinOp::SanitizeIntRange => {
            let (x, lo, hi) = (vals[0].as_i64()?, vals[1].as_i64()?, vals[2].as_i64()?);
            checked_clamp(x, lo, hi).map(Value::Int).ok_or_else(|| {
                MirageError::new(
                    "E009_BOUNDS",
                    format!("{} invalid range [{lo}..={hi}]", op.name()),
                )
            })
        }
        BuiltinOp::OptionIsSome => match &vals[0] {
            Value::OptionSome(_) => Ok(Value::Bool(true)),
            Value::OptionNone => Ok(Value::Bool(false)),
            _ => Err(MirageError::new(
                "E001_RUNTIME_TYPE",
                "option_is_some requires Option",
            )),
        },
        BuiltinOp::OptionUnwrapOr => match vals.remove(0) {
            Value::OptionSome(v) => Ok(*v),
            Value::OptionNone => Ok(vals.remove(0)),
            _ => Err(MirageError::new(
                "E001_RUNTIME_TYPE",
                "option_unwrap_or requires Option",
            )),
        },
        _ => unreachable!(),
    }
}

fn eval_collection_builtin(op: BuiltinOp, vals: Vec<Value>) -> Result<(Value, u64), MirageError> {
    match op {
        BuiltinOp::ListEmpty
        | BuiltinOp::ListLen
        | BuiltinOp::ListGet
        | BuiltinOp::ListGetOpt
        | BuiltinOp::ListPush
        | BuiltinOp::ListContains => eval_list_builtin(op, vals),
        _ => eval_map_builtin(op, vals),
    }
}

fn eval_list_builtin(op: BuiltinOp, mut vals: Vec<Value>) -> Result<(Value, u64), MirageError> {
    match op {
        BuiltinOp::ListEmpty => Ok((Value::List(Vec::new()), 1)),
        BuiltinOp::ListLen => match &vals[0] {
            Value::List(xs) => Ok((Value::Int(xs.len() as i64), 1)),
            _ => Err(MirageError::new(
                "E001_RUNTIME_TYPE",
                "list_len requires List",
            )),
        },
        BuiltinOp::ListGet => match &vals[0] {
            Value::List(xs) => {
                let i = vals[1].as_i64()?;
                let u = usize::try_from(i)
                    .ok()
                    .filter(|idx| *idx < xs.len())
                    .ok_or_else(|| MirageError::new("E009_BOUNDS", "list_get out of bounds"))?;
                Ok((xs[u].clone(), 1))
            }
            _ => Err(MirageError::new(
                "E001_RUNTIME_TYPE",
                "list_get requires List",
            )),
        },
        BuiltinOp::ListGetOpt => match &vals[0] {
            Value::List(xs) => {
                let i = vals[1].as_i64()?;
                let out = usize::try_from(i)
                    .ok()
                    .and_then(|u| xs.get(u))
                    .cloned()
                    .map(|v| Value::OptionSome(Box::new(v)))
                    .unwrap_or(Value::OptionNone);
                Ok((out, 1))
            }
            _ => Err(MirageError::new(
                "E001_RUNTIME_TYPE",
                "list_get_opt requires List",
            )),
        },
        BuiltinOp::ListPush => match vals.remove(0) {
            Value::List(mut xs) => {
                let cost = xs.len() as u64 + 1;
                xs.push(vals.remove(0));
                Ok((Value::List(xs), cost))
            }
            _ => Err(MirageError::new(
                "E001_RUNTIME_TYPE",
                "list_push requires List",
            )),
        },
        BuiltinOp::ListContains => match &vals[0] {
            Value::List(xs) => Ok((Value::Bool(xs.contains(&vals[1])), xs.len() as u64 + 1)),
            _ => Err(MirageError::new(
                "E001_RUNTIME_TYPE",
                "list_contains requires List",
            )),
        },
        _ => unreachable!(),
    }
}

fn integer_map_key(key: &str) -> Option<i64> {
    key.parse::<i64>().ok().filter(|n| n.to_string() == key)
}

fn eval_map_keys(value: &Value, ty: &Ty) -> Result<Vec<Value>, MirageError> {
    let (Value::Map(m), Ty::Map(key_ty, _)) = (value, ty) else {
        return Err(MirageError::new(
            "E001_RUNTIME_TYPE",
            "map_keys requires Map",
        ));
    };
    match key_ty.as_ref() {
        Ty::Str => Ok(m.keys().cloned().map(Value::Str).collect()),
        Ty::Int => m
            .keys()
            .map(|k| {
                integer_map_key(k)
                    .map(Value::Int)
                    .ok_or_else(|| MirageError::new("E001_RUNTIME_TYPE", "Invalid integer map key"))
            })
            .collect(),
        _ => Err(MirageError::new(
            "E001_RUNTIME_TYPE",
            "Map key must be Str or Int",
        )),
    }
}

fn eval_map_builtin(op: BuiltinOp, mut vals: Vec<Value>) -> Result<(Value, u64), MirageError> {
    match op {
        BuiltinOp::MapEmpty => Ok((Value::Map(BTreeMap::new()), 1)),
        BuiltinOp::MapLen => match &vals[0] {
            Value::Map(m) => Ok((Value::Int(m.len() as i64), 1)),
            _ => Err(MirageError::new(
                "E001_RUNTIME_TYPE",
                "map_len requires Map",
            )),
        },
        BuiltinOp::MapContains => match &vals[0] {
            Value::Map(m) => Ok((Value::Bool(m.contains_key(&val_map_key(&vals[1])?)), 2)),
            _ => Err(MirageError::new(
                "E001_RUNTIME_TYPE",
                "map_contains requires Map",
            )),
        },
        BuiltinOp::MapGet => match &vals[0] {
            Value::Map(m) => Ok((
                m.get(&val_map_key(&vals[1])?)
                    .cloned()
                    .unwrap_or_else(|| vals[2].clone()),
                2,
            )),
            _ => Err(MirageError::new(
                "E001_RUNTIME_TYPE",
                "map_get requires Map",
            )),
        },
        BuiltinOp::MapLookup => match &vals[0] {
            Value::Map(m) => {
                let out = m
                    .get(&val_map_key(&vals[1])?)
                    .cloned()
                    .map(|v| Value::OptionSome(Box::new(v)))
                    .unwrap_or(Value::OptionNone);
                Ok((out, 2))
            }
            _ => Err(MirageError::new(
                "E001_RUNTIME_TYPE",
                "map_lookup requires Map",
            )),
        },
        BuiltinOp::MapPut => match vals.remove(0) {
            Value::Map(mut m) => {
                let cost = m.len() as u64 + 1;
                let k = val_map_key(&vals[0])?;
                m.insert(k, vals[1].clone());
                Ok((Value::Map(m), cost))
            }
            _ => Err(MirageError::new(
                "E001_RUNTIME_TYPE",
                "map_put requires Map",
            )),
        },
        _ => unreachable!(),
    }
}

fn spend_budget(rem: i64, cost: i64) -> Option<i64> {
    (cost >= 0 && cost <= rem).then(|| rem - cost)
}

fn checked_clamp(x: i64, lo: i64, hi: i64) -> Option<i64> {
    (lo <= hi).then(|| x.clamp(lo, hi))
}

fn utf8_len(s: &str) -> i64 {
    s.len() as i64
}

fn eval_security_builtin(op: BuiltinOp, mut vals: Vec<Value>) -> Result<Value, MirageError> {
    match op {
        BuiltinOp::TrustLiteral | BuiltinOp::UnwrapTrusted => Ok(vals.remove(0)),
        BuiltinOp::UntrustedLen => match &vals[0] {
            Value::Str(s) => Ok(Value::Int(utf8_len(s))),
            Value::Bytes(bs) => Ok(Value::Int(bs.len() as i64)),
            _ => Err(MirageError::new(
                "E001_RUNTIME_TYPE",
                "untrusted_len requires Str/Bytes",
            )),
        },
        BuiltinOp::SanitizeAlnum => {
            let clean: String = vals[0]
                .as_str()?
                .chars()
                .filter(|c| c.is_ascii_alphanumeric() || *c == '_')
                .collect();
            Ok(Value::Str(clean))
        }
        BuiltinOp::ValidateAlnum => {
            let s = vals[0].as_str()?;
            if s.chars().all(|c| c.is_ascii_alphanumeric() || c == '_') {
                Ok(Value::OptionSome(Box::new(Value::Str(s.to_string()))))
            } else {
                Ok(Value::OptionNone)
            }
        }
        BuiltinOp::ValidateIntRange => {
            let (x, lo, hi) = (vals[0].as_i64()?, vals[1].as_i64()?, vals[2].as_i64()?);
            if lo > hi {
                return Err(MirageError::new(
                    "E009_BOUNDS",
                    format!("validate_int_range invalid range [{lo}..={hi}]"),
                ));
            }
            if x >= lo && x <= hi {
                Ok(Value::OptionSome(Box::new(Value::Int(x))))
            } else {
                Ok(Value::OptionNone)
            }
        }
        BuiltinOp::RedactPii => Ok(Value::Str("[REDACTED]".to_string())),
        BuiltinOp::PiiWrap => Ok(vals.remove(0)),
        BuiltinOp::PiiLen => match &vals[0] {
            Value::Str(s) => Ok(Value::Int(utf8_len(s))),
            Value::Bytes(bs) => Ok(Value::Int(bs.len() as i64)),
            _ => Err(MirageError::new(
                "E001_RUNTIME_TYPE",
                "pii_len requires Pii<Str|Bytes>",
            )),
        },
        BuiltinOp::PiiEq => Ok(Value::Bool(vals[0] == vals[1])),
        BuiltinOp::BudgetRemaining | BuiltinOp::BudgetClose => Ok(Value::Int(vals[0].as_i64()?)),
        BuiltinOp::BudgetSpend => {
            let rem = vals[0].as_i64()?;
            let cost = vals[1].as_i64()?;
            spend_budget(rem, cost).map(Value::Budget).ok_or_else(|| {
                MirageError::new(
                    "E010_BUDGET_EXHAUSTED",
                    format!("Cannot spend {cost} from budget {rem}"),
                )
            })
        }
        _ => unreachable!(),
    }
}

fn val_map_key(v: &Value) -> Result<String, MirageError> {
    match v {
        Value::Str(s) => Ok(s.clone()),
        Value::Int(n) => Ok(n.to_string()),
        _ => Err(MirageError::new(
            "E001_RUNTIME_TYPE",
            "Map key must be Str or Int",
        )),
    }
}

fn index_bricks(
    all_bricks: &BTreeMap<String, CanonicalBrick>,
) -> BTreeMap<String, &CanonicalBrick> {
    all_bricks
        .values()
        .map(|b| (b.merkle_hash.clone(), b))
        .collect()
}

fn run_brick(
    brick: &CanonicalBrick,
    args: Vec<Value>,
    all_bricks: &BTreeMap<String, CanonicalBrick>,
    contracts: ContractMode,
) -> Result<(Value, u64), MirageError> {
    let by_hash = index_bricks(all_bricks);
    let mut ev = Evaluator {
        bricks_by_hash: &by_hash,
        env: args,
        fuel_used: 0,
        contracts,
    };
    let val = ev.eval_brick_body(brick)?;
    Ok((val, ev.fuel_used))
}

pub(crate) fn eval_slot_metered(
    brick: &CanonicalBrick,
    args: Vec<Value>,
    all_bricks: &BTreeMap<String, CanonicalBrick>,
) -> Result<(Value, u64), MirageError> {
    run_brick(brick, args, all_bricks, ContractMode::All)
}

pub fn eval_brick_with_checked_calls(
    brick: &CanonicalBrick,
    args: Vec<Value>,
    all_bricks: &BTreeMap<String, CanonicalBrick>,
) -> Result<(Value, u64), MirageError> {
    run_brick(brick, args, all_bricks, ContractMode::Callees)
}

pub fn eval_brick_metered(
    brick: &CanonicalBrick,
    args: Vec<Value>,
    all_bricks: &BTreeMap<String, CanonicalBrick>,
) -> Result<(Value, u64), MirageError> {
    run_brick(brick, args, all_bricks, ContractMode::Unchecked)
}

pub fn eval_brick(
    brick: &CanonicalBrick,
    args: Vec<Value>,
    all_bricks: &BTreeMap<String, CanonicalBrick>,
) -> Result<Value, MirageError> {
    eval_brick_metered(brick, args, all_bricks).map(|(v, _)| v)
}

pub fn eval_brick_requires(
    brick: &CanonicalBrick,
    args: &[Value],
    all_bricks: &BTreeMap<String, CanonicalBrick>,
) -> Result<bool, MirageError> {
    let by_hash = index_bricks(all_bricks);
    let mut ev = Evaluator {
        bricks_by_hash: &by_hash,
        env: args.to_vec(),
        fuel_used: 0,
        contracts: ContractMode::All,
    };
    ev.clauses(&brick.contract.requires, Evaluator::eval_clause)
}

pub fn eval_brick_ensures(
    brick: &CanonicalBrick,
    args: &[Value],
    result: &Value,
    all_bricks: &BTreeMap<String, CanonicalBrick>,
) -> Result<bool, MirageError> {
    let by_hash = index_bricks(all_bricks);
    let mut env = args.to_vec();
    env.push(result.clone());
    let mut ev = Evaluator {
        bricks_by_hash: &by_hash,
        env,
        fuel_used: 0,
        contracts: ContractMode::All,
    };
    ev.clauses(&brick.contract.ensures, Evaluator::eval_clause)
}

#[cfg(kani)]
mod proofs {
    use super::*;

    #[kani::proof]
    fn loop_range_matches_integer_span() {
        let (lo, hi, fuel): (i64, i64, i64) = kani::any();
        let span = i128::from(hi) - i128::from(lo);
        let fits = span >= 0 && span <= i128::from(fuel) && span <= i128::from(LOOP_FUEL_HARD_MAX);
        let range = loop_range(lo, hi, fuel);
        assert_eq!(range.is_ok(), fits);
        if let Ok(r) = range {
            assert_eq!((r.start, r.end), (lo, hi));
        }
        kani::cover!(lo == i64::MIN && hi == i64::MAX && !fits);
        kani::cover!(span == i128::from(LOOP_FUEL_HARD_MAX) && fits);
    }

    #[kani::proof]
    fn nested_logic_short_circuits() {
        let (a, b, c, fail): (bool, bool, bool, bool) = kani::any();
        let outer = if kani::any() { BinOp::And } else { BinOp::Or };
        let inner = if kani::any() { BinOp::And } else { BinOp::Or };
        let mut visits = 0;
        let result = eval_logic(outer, a, || {
            visits += 1;
            eval_logic(inner, b, || {
                visits += 1;
                if fail { Err(()) } else { Ok(c) }
            })
        });
        let needs_b = a == (outer == BinOp::And);
        let needs_c = needs_b && b == (inner == BinOp::And);
        assert_eq!(visits, u8::from(needs_b) + u8::from(needs_c));
        let rhs = if inner == BinOp::And { b && c } else { b || c };
        let value = if outer == BinOp::And {
            a && rhs
        } else {
            a || rhs
        };
        assert_eq!(result, if needs_c && fail { Err(()) } else { Ok(value) });
        kani::cover!(fail && visits == 0);
        kani::cover!(fail && visits == 1);
        kani::cover!(result.is_err());
    }

    fn run_logic_tree(
        tree: mirage_ir::codec::roundtrip::Tree,
        fail_at: u8,
    ) -> (Result<bool, u8>, u8) {
        let (op, (left, a, b), (right, c, d)) = tree;
        let mut visited = 0;
        let mut leaf = |index: u8, value| {
            visited |= 1 << index;
            if index == fail_at {
                Err(index)
            } else {
                Ok(value)
            }
        };
        let result = (|| {
            let lhs = eval_logic(left, leaf(0, a)?, || leaf(1, b))?;
            eval_logic(op, lhs, || eval_logic(right, leaf(2, c)?, || leaf(3, d)))
        })();
        (result, visited)
    }

    #[kani::proof]
    #[kani::unwind(3)]
    fn serialized_logic_preserves_execution() {
        let op = || if kani::any() { BinOp::And } else { BinOp::Or };
        let tree = (
            op(),
            (op(), kani::any(), kani::any()),
            (op(), kani::any(), kani::any()),
        );
        let fail_at: u8 = kani::any();
        let decoded = mirage_ir::codec::roundtrip::roundtrip_tree(&tree);
        let before = run_logic_tree(tree, fail_at);
        let after = run_logic_tree(decoded, fail_at);
        assert_eq!(after, before);
        kani::cover!(after.0.is_err());
        kani::cover!(after.0.is_ok() && after.1 == 1 && fail_at == 3);
        kani::cover!(after.0.is_ok() && after.1 == 15);
    }

    #[kani::proof]
    fn budget_conservation() {
        let (rem, cost) = (kani::any(), kani::any());
        match spend_budget(rem, cost) {
            None => {
                assert!(cost < 0 || cost > rem);
            }
            Some(next) => {
                assert!(cost >= 0 && next >= 0 && next <= rem);
                assert_eq!(next + cost, rem);
            }
        }
    }

    #[kani::proof]
    fn clamp_contract() {
        let (x, lo, hi) = (kani::any(), kani::any(), kani::any());
        match checked_clamp(x, lo, hi) {
            None => {
                assert!(lo > hi);
            }
            Some(v) => {
                assert!(lo <= v && v <= hi);
                assert_eq!(
                    v,
                    if x < lo {
                        lo
                    } else if x > hi {
                        hi
                    } else {
                        x
                    }
                );
            }
        }
    }

    #[kani::proof]
    #[kani::unwind(5)]
    fn utf8_scalar_length() {
        let c: char = kani::any();
        let mut buf = [0; 4];
        let expected = match c as u32 {
            0..=0x7f => 1,
            0x80..=0x7ff => 2,
            0x800..=0xffff => 3,
            _ => 4,
        };
        assert_eq!(utf8_len(c.encode_utf8(&mut buf)), expected);
    }
}

#[cfg(test)]
mod roundtrip;

#[cfg(test)]
mod call_cases;

#[cfg(kani)]
mod scoped;

#[cfg(kani)]
mod calls;
