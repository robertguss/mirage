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
    pub fn as_i64(&self) -> Result<i64, MirageError> {
        match self {
            Self::Int(n) | Self::Budget(n) => Ok(*n),
            _ => Err(MirageError::new("E001_RUNTIME_TYPE", "Expected Int value")),
        }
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
            Ty::Map(_, val_ty) => decode_map_json(jv, val_ty, schema),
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

fn decode_map_json(jv: &JsonVal, val_ty: &Ty, schema: &Schema) -> Result<Value, MirageError> {
    let obj = jv
        .as_obj()
        .ok_or_else(|| MirageError::new("E002_JSON_DECODE", "Expected Map object"))?;
    let mut out = BTreeMap::new();
    for (k, v) in obj {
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

struct Evaluator<'a> {
    bricks_by_hash: &'a BTreeMap<String, &'a CanonicalBrick>,
    env: Vec<Value>,
    fuel_used: u64,
}

impl<'a> Evaluator<'a> {
    fn eval(&mut self, expr: &IrExpr) -> Result<Value, MirageError> {
        self.fuel_used = self.fuel_used.saturating_add(1);
        match &expr.kind {
            IrKind::IntLit(n) => Ok(Value::Int(*n)),
            IrKind::BoolLit(b) => Ok(Value::Bool(*b)),
            IrKind::StrLit(s) => Ok(Value::Str(s.clone())),
            IrKind::BytesLit(bs) => Ok(Value::Bytes(bs.clone())),
            IrKind::Var(idx) => {
                let len = self.env.len();
                assert!(*idx < len);
                Ok(self.env[len - 1 - *idx].clone())
            }
            IrKind::Unary { op, expr: sub } => self.eval_unary(*op, sub),
            IrKind::Binary { op, left, right } => self.eval_binary(*op, left, right),
            IrKind::Let { value, body } => {
                let v = self.eval(value)?;
                self.env.push(v);
                let out = self.eval(body);
                self.env.pop();
                out
            }
            IrKind::If {
                cond,
                then_br,
                else_br,
            } => {
                if self.eval(cond)?.as_bool()? {
                    self.eval(then_br)
                } else {
                    self.eval(else_br)
                }
            }
            IrKind::Match { scrutinee, arms } => self.eval_match(scrutinee, arms),
            IrKind::ForFold {
                start,
                end,
                fuel_max,
                init,
                step,
            } => self.eval_for(start, end, *fuel_max, init, step),
            IrKind::RecordLit { name, fields } => self.eval_record_lit(name, fields),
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

    fn eval_unary(&mut self, op: UnOp, sub: &IrExpr) -> Result<Value, MirageError> {
        let v = self.eval(sub)?;
        match op {
            UnOp::Neg => Ok(Value::Int(v.as_i64()?.checked_neg().ok_or_else(|| {
                MirageError::new("E003_OVERFLOW", "Integer negation overflow")
            })?)),
            UnOp::Not => Ok(Value::Bool(!v.as_bool()?)),
        }
    }

    fn eval_record_lit(
        &mut self,
        name: &str,
        fields: &[(String, IrExpr)],
    ) -> Result<Value, MirageError> {
        let mut m = BTreeMap::new();
        for (fname, fexpr) in fields {
            m.insert(fname.clone(), self.eval(fexpr)?);
        }
        Ok(Value::Record {
            name: name.to_string(),
            fields: m,
        })
    }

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

    fn eval_call_brick(
        &mut self,
        callee_hash: &str,
        args: &[IrExpr],
    ) -> Result<Value, MirageError> {
        let mut vals = Vec::with_capacity(args.len());
        for a in args {
            vals.push(self.eval(a)?);
        }
        let callee = self
            .bricks_by_hash
            .get(callee_hash)
            .copied()
            .ok_or_else(|| {
                MirageError::new(
                    "E005_CALLEE_MISSING",
                    format!("Missing callee hash {callee_hash}"),
                )
            })?;
        let mut sub = Evaluator {
            bricks_by_hash: self.bricks_by_hash,
            env: vals,
            fuel_used: 0,
        };
        let res = sub.eval(&callee.body)?;
        self.fuel_used = self.fuel_used.saturating_add(sub.fuel_used);
        Ok(res)
    }

    fn eval_binary(
        &mut self,
        op: BinOp,
        left: &IrExpr,
        right: &IrExpr,
    ) -> Result<Value, MirageError> {
        if matches!(op, BinOp::And) {
            let lv = self.eval(left)?.as_bool()?;
            return Ok(Value::Bool(if !lv {
                false
            } else {
                self.eval(right)?.as_bool()?
            }));
        }
        if matches!(op, BinOp::Or) {
            let lv = self.eval(left)?.as_bool()?;
            return Ok(Value::Bool(if lv {
                true
            } else {
                self.eval(right)?.as_bool()?
            }));
        }
        let lv = self.eval(left)?;
        let rv = self.eval(right)?;
        match op {
            BinOp::Add => Ok(Value::Int(
                lv.as_i64()?
                    .checked_add(rv.as_i64()?)
                    .ok_or_else(|| MirageError::new("E003_OVERFLOW", "Add overflow"))?,
            )),
            BinOp::Sub => Ok(Value::Int(
                lv.as_i64()?
                    .checked_sub(rv.as_i64()?)
                    .ok_or_else(|| MirageError::new("E003_OVERFLOW", "Sub overflow"))?,
            )),
            BinOp::Mul => Ok(Value::Int(
                lv.as_i64()?
                    .checked_mul(rv.as_i64()?)
                    .ok_or_else(|| MirageError::new("E003_OVERFLOW", "Mul overflow"))?,
            )),
            BinOp::Div => {
                let d = rv.as_i64()?;
                if d == 0 {
                    return Err(MirageError::new("E006_DIV_ZERO", "Division by zero"));
                }
                Ok(Value::Int(lv.as_i64()?.checked_div(d).ok_or_else(
                    || MirageError::new("E003_OVERFLOW", "Div overflow"),
                )?))
            }
            BinOp::Mod => {
                let d = rv.as_i64()?;
                if d == 0 {
                    return Err(MirageError::new("E006_DIV_ZERO", "Modulo by zero"));
                }
                Ok(Value::Int(lv.as_i64()?.checked_rem(d).ok_or_else(
                    || MirageError::new("E003_OVERFLOW", "Mod overflow"),
                )?))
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
                (MatchPatIr::Ok, Value::ResultOk(inner)) => {
                    self.env.push((**inner).clone());
                    let r = self.eval(&arm.body);
                    self.env.pop();
                    return r;
                }
                (MatchPatIr::Err, Value::ResultErr(inner)) => {
                    self.env.push((**inner).clone());
                    let r = self.eval(&arm.body);
                    self.env.pop();
                    return r;
                }
                (MatchPatIr::Some, Value::OptionSome(inner)) => {
                    self.env.push((**inner).clone());
                    let r = self.eval(&arm.body);
                    self.env.pop();
                    return r;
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
        let cap = fuel_max.min(LOOP_FUEL_HARD_MAX);
        if hi < lo || hi - lo > cap {
            return Err(MirageError::new(
                "E008_FUEL_EXCEEDED",
                format!("Loop range {lo}..{hi} exceeds cap {cap}"),
            ));
        }
        let mut acc = self.eval(init)?;
        for idx in lo..hi {
            self.env.push(Value::Int(idx));
            self.env.push(acc);
            let next_res = self.eval(step);
            self.env.pop();
            self.env.pop();
            acc = next_res?;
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
            | BuiltinOp::OptionIsSome
            | BuiltinOp::OptionUnwrapOr => eval_scalar_builtin(op, vals),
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
            | BuiltinOp::MapPut
            | BuiltinOp::MapKeys => {
                let (res, cost) = eval_collection_builtin(op, vals)?;
                self.fuel_used = self.fuel_used.saturating_add(cost);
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
                let i = vals[1].as_i64()?;
                let u = usize::try_from(i)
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
        BuiltinOp::StrLen => Ok(Value::Int(vals[0].as_str()?.len() as i64)),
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
        BuiltinOp::IntClamp => {
            let (x, lo, hi) = (vals[0].as_i64()?, vals[1].as_i64()?, vals[2].as_i64()?);
            if lo > hi {
                return Err(MirageError::new(
                    "E009_BOUNDS",
                    format!("int_clamp invalid range [{lo}..={hi}]"),
                ));
            }
            Ok(Value::Int(x.clamp(lo, hi)))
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
        BuiltinOp::MapKeys => match &vals[0] {
            Value::Map(m) => Ok((
                Value::List(m.keys().map(|k| Value::Str(k.clone())).collect()),
                m.len() as u64 + 1,
            )),
            _ => Err(MirageError::new(
                "E001_RUNTIME_TYPE",
                "map_keys requires Map",
            )),
        },
        _ => unreachable!(),
    }
}

fn eval_security_builtin(op: BuiltinOp, mut vals: Vec<Value>) -> Result<Value, MirageError> {
    match op {
        BuiltinOp::TrustLiteral | BuiltinOp::UnwrapTrusted => Ok(vals.remove(0)),
        BuiltinOp::UntrustedLen => match &vals[0] {
            Value::Str(s) => Ok(Value::Int(s.len() as i64)),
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
        BuiltinOp::SanitizeIntRange => {
            let v = vals[0].as_i64()?;
            let lo = vals[1].as_i64()?;
            let hi = vals[2].as_i64()?;
            Ok(Value::Int(v.clamp(lo, hi)))
        }
        BuiltinOp::RedactPii => Ok(Value::Str("[REDACTED]".to_string())),
        BuiltinOp::PiiWrap => Ok(vals.remove(0)),
        BuiltinOp::PiiLen => match &vals[0] {
            Value::Str(s) => Ok(Value::Int(s.len() as i64)),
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
            if cost < 0 || cost > rem {
                return Err(MirageError::new(
                    "E010_BUDGET_EXHAUSTED",
                    format!("Cannot spend {cost} from budget {rem}"),
                ));
            }
            Ok(Value::Budget(rem - cost))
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

pub fn eval_brick_metered(
    brick: &CanonicalBrick,
    args: Vec<Value>,
    all_bricks: &BTreeMap<String, CanonicalBrick>,
) -> Result<(Value, u64), MirageError> {
    assert!(args.len() == brick.param_types.len());
    let mut by_hash = BTreeMap::new();
    for b in all_bricks.values() {
        by_hash.insert(b.merkle_hash.clone(), b);
    }
    let mut ev = Evaluator {
        bricks_by_hash: &by_hash,
        env: args,
        fuel_used: 0,
    };
    let val = ev.eval(&brick.body)?;
    Ok((val, ev.fuel_used))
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
    let mut by_hash = BTreeMap::new();
    for b in all_bricks.values() {
        by_hash.insert(b.merkle_hash.clone(), b);
    }
    for req in &brick.contract.requires {
        let mut ev = Evaluator {
            bricks_by_hash: &by_hash,
            env: args.to_vec(),
            fuel_used: 0,
        };
        if !ev.eval(req)?.as_bool()? {
            return Ok(false);
        }
    }
    Ok(true)
}

pub fn eval_brick_ensures(
    brick: &CanonicalBrick,
    args: &[Value],
    result: &Value,
    all_bricks: &BTreeMap<String, CanonicalBrick>,
) -> Result<bool, MirageError> {
    let mut by_hash = BTreeMap::new();
    for b in all_bricks.values() {
        by_hash.insert(b.merkle_hash.clone(), b);
    }
    let mut env = args.to_vec();
    env.push(result.clone());
    for ens in &brick.contract.ensures {
        let mut ev = Evaluator {
            bricks_by_hash: &by_hash,
            env: env.clone(),
            fuel_used: 0,
        };
        if !ev.eval(ens)?.as_bool()? {
            return Ok(false);
        }
    }
    Ok(true)
}
