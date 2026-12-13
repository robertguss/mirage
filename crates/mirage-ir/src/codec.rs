use crate::ir::{
    BinOp, BrickContract, BrickLabels, BuiltinOp, CanonicalBrick, IrExpr, IrKind, MatchArmIr,
    MatchPatIr, UnOp,
};
use crate::types::{EnumDef, RecordDef, Schema, Ty};
use mirage_core::bounds::{
    ARMS_MAX, AST_NODES_MAX, EXPR_DEPTH_MAX, FIELDS_MAX, PARAMS_MAX, SOURCE_BYTES_MAX, VARIANTS_MAX,
};
use mirage_core::error::MirageError;
use mirage_core::sha256::domain_hash_hex;
use std::collections::BTreeMap;

const TY_INT: u8 = 1;
const TY_BOOL: u8 = 2;
const IR_INT: u8 = 1;
const IR_VAR: u8 = 5;
const IR_LET: u8 = 8;
const IR_IF: u8 = 9;
const IR_BOOL: u8 = 2;
const IR_BINARY: u8 = 7;
const TY_DEPTH_MAX: usize = 32;
const RECORDS_MAX: usize = 512;
const ENUMS_MAX: usize = 512;
const CLAUSES_MAX: usize = 128;

fn push_u32(buf: &mut Vec<u8>, v: usize) {
    let n = u32::try_from(v).expect("canonical length fits u32");
    buf.extend_from_slice(&n.to_be_bytes());
}

fn push_str(buf: &mut Vec<u8>, s: &str) {
    push_u32(buf, s.len());
    buf.extend_from_slice(s.as_bytes());
}

pub fn encode_ty(buf: &mut Vec<u8>, ty: &Ty) {
    match ty {
        Ty::Int => buf.push(TY_INT),
        Ty::Bool => buf.push(TY_BOOL),
        Ty::Str => buf.push(3),
        Ty::Bytes => buf.push(4),
        Ty::Budget => buf.push(5),
        Ty::Result(ok, err) => {
            buf.push(6);
            encode_ty(buf, ok);
            encode_ty(buf, err);
        }
        Ty::List(inner) => {
            buf.push(7);
            encode_ty(buf, inner);
        }
        Ty::Map(k, v) => {
            buf.push(8);
            encode_ty(buf, k);
            encode_ty(buf, v);
        }
        Ty::Trusted(inner) => {
            buf.push(9);
            encode_ty(buf, inner);
        }
        Ty::Untrusted(inner) => {
            buf.push(10);
            encode_ty(buf, inner);
        }
        Ty::Pii(inner) => {
            buf.push(11);
            encode_ty(buf, inner);
        }
        Ty::Record(name) => {
            buf.push(12);
            push_str(buf, name);
        }
        Ty::Enum(name) => {
            buf.push(13);
            push_str(buf, name);
        }
        Ty::Option(inner) => {
            buf.push(14);
            encode_ty(buf, inner);
        }
    }
}

fn encode_ir_list(buf: &mut Vec<u8>, items: &[IrExpr]) {
    push_u32(buf, items.len());
    for item in items {
        encode_ir(buf, item);
    }
}

fn encode_match_ir(buf: &mut Vec<u8>, scrutinee: &IrExpr, arms: &[MatchArmIr]) {
    buf.push(10);
    encode_ir(buf, scrutinee);
    push_u32(buf, arms.len());
    for arm in arms {
        match &arm.pat {
            MatchPatIr::EnumVariant { enum_name, variant } => {
                buf.push(1);
                push_str(buf, enum_name);
                push_str(buf, variant);
            }
            MatchPatIr::Ok => buf.push(2),
            MatchPatIr::Err => buf.push(3),
            MatchPatIr::Some => buf.push(4),
            MatchPatIr::None => buf.push(5),
        }
        encode_ir(buf, &arm.body);
    }
}

fn encode_ir_compound(buf: &mut Vec<u8>, kind: &IrKind) {
    match kind {
        IrKind::Match { scrutinee, arms } => encode_match_ir(buf, scrutinee, arms),
        IrKind::ForFold {
            start,
            end,
            fuel_max,
            init,
            step,
        } => {
            buf.push(11);
            encode_ir(buf, start);
            encode_ir(buf, end);
            buf.extend_from_slice(&fuel_max.to_be_bytes());
            encode_ir(buf, init);
            encode_ir(buf, step);
        }
        IrKind::RecordLit { name, fields } => {
            buf.push(12);
            push_str(buf, name);
            push_u32(buf, fields.len());
            for (fname, fexpr) in fields {
                push_str(buf, fname);
                encode_ir(buf, fexpr);
            }
        }
        IrKind::FieldAccess { base, field } => {
            buf.push(13);
            encode_ir(buf, base);
            push_str(buf, field);
        }
        IrKind::EnumLit { enum_name, variant } => {
            buf.push(14);
            push_str(buf, enum_name);
            push_str(buf, variant);
        }
        IrKind::ResultOk(inner) => {
            buf.push(15);
            encode_ir(buf, inner);
        }
        IrKind::ResultErr(inner) => {
            buf.push(16);
            encode_ir(buf, inner);
        }
        IrKind::Builtin { op, args } => {
            buf.push(17);
            buf.push(op.tag());
            encode_ir_list(buf, args);
        }
        IrKind::CallBrick {
            callee_hash, args, ..
        } => {
            buf.push(18);
            push_str(buf, callee_hash);
            encode_ir_list(buf, args);
        }
        IrKind::Hole { name } => {
            buf.push(19);
            push_str(buf, name);
        }
        IrKind::OptionSome(inner) => {
            buf.push(20);
            encode_ir(buf, inner);
        }
        IrKind::OptionNone => {
            buf.push(21);
        }
        _ => unreachable!(),
    }
}

fn encode_int(buf: &mut Vec<u8>, value: i64) {
    buf.push(IR_INT);
    buf.extend_from_slice(&value.to_be_bytes());
}

fn encode_var(buf: &mut Vec<u8>, idx: usize) {
    buf.push(IR_VAR);
    push_u32(buf, idx);
}

fn encode_bool(buf: &mut Vec<u8>, value: bool) {
    buf.push(IR_BOOL);
    buf.push(u8::from(value));
}

fn encode_binary<T>(
    buf: &mut Vec<u8>,
    op: BinOp,
    left: &T,
    right: &T,
    encode: impl Fn(&mut Vec<u8>, &T),
) {
    buf.push(IR_BINARY);
    buf.push(op.tag());
    encode(buf, left);
    encode(buf, right);
}

pub fn encode_ir(buf: &mut Vec<u8>, expr: &IrExpr) {
    encode_ty(buf, &expr.ty);
    match &expr.kind {
        IrKind::IntLit(v) => encode_int(buf, *v),
        IrKind::BoolLit(b) => encode_bool(buf, *b),
        IrKind::StrLit(s) => {
            buf.push(3);
            push_str(buf, s);
        }
        IrKind::BytesLit(bs) => {
            buf.push(4);
            push_u32(buf, bs.len());
            buf.extend_from_slice(bs);
        }
        IrKind::Var(idx) => encode_var(buf, *idx),
        IrKind::Unary { op, expr } => {
            buf.push(6);
            buf.push(op.tag());
            encode_ir(buf, expr);
        }
        IrKind::Binary { op, left, right } => {
            encode_binary(buf, *op, left.as_ref(), right.as_ref(), encode_ir)
        }
        IrKind::Let { value, body } => {
            buf.push(IR_LET);
            encode_ir(buf, value);
            encode_ir(buf, body);
        }
        IrKind::If {
            cond,
            then_br,
            else_br,
        } => {
            buf.push(IR_IF);
            encode_ir(buf, cond);
            encode_ir(buf, then_br);
            encode_ir(buf, else_br);
        }
        other => encode_ir_compound(buf, other),
    }
}

fn encode_spend_limit(buf: &mut Vec<u8>, limit: Option<i64>) {
    buf.push(u8::from(limit.is_some()));
    if let Some(value) = limit {
        buf.extend_from_slice(&value.to_be_bytes());
    }
}

fn encode_field_bound(buf: &mut Vec<u8>, bound: Option<(i64, i64)>) {
    buf.push(u8::from(bound.is_some()));
    if let Some((lo, hi)) = bound {
        buf.extend_from_slice(&lo.to_be_bytes());
        buf.extend_from_slice(&hi.to_be_bytes());
    }
}

pub fn encode_brick_bytes(
    param_types: &[Ty],
    return_ty: &Ty,
    contract: &BrickContract,
    body: &IrExpr,
) -> Vec<u8> {
    let mut buf = Vec::with_capacity(512);
    push_u32(&mut buf, param_types.len());
    for pt in param_types {
        encode_ty(&mut buf, pt);
    }
    encode_ty(&mut buf, return_ty);
    encode_ir_list(&mut buf, &contract.requires);
    encode_ir_list(&mut buf, &contract.ensures);
    encode_spend_limit(&mut buf, contract.spend_limit);
    encode_ir(&mut buf, body);
    buf
}

pub fn encode_schema_bytes(schema: &Schema) -> Vec<u8> {
    let mut buf = Vec::with_capacity(512);
    push_u32(&mut buf, schema.enums.len());
    for en in schema.enums.values() {
        push_str(&mut buf, &en.name);
        push_u32(&mut buf, en.variants.len());
        for v in &en.variants {
            push_str(&mut buf, v);
        }
    }
    push_u32(&mut buf, schema.records.len());
    for rec in schema.records.values() {
        push_str(&mut buf, &rec.name);
        push_u32(&mut buf, rec.fields.len());
        for (fname, fty) in &rec.fields {
            push_str(&mut buf, fname);
            encode_ty(&mut buf, fty);
            encode_field_bound(&mut buf, rec.field_bounds.get(fname).copied());
        }
    }
    buf
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
struct CodecErr(&'static str);

impl CodecErr {
    fn into_mirage(self) -> MirageError {
        MirageError::new("C010_CODEC_DECODE", self.0)
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct DecodedBrickBody {
    pub param_types: Vec<Ty>,
    pub return_ty: Ty,
    pub contract: BrickContract,
    pub body: IrExpr,
}

struct Cursor<'a> {
    bytes: &'a [u8],
    pos: usize,
    nodes: usize,
}

impl<'a> Cursor<'a> {
    fn new(bytes: &'a [u8]) -> Self {
        Self {
            bytes,
            pos: 0,
            nodes: 0,
        }
    }

    fn read_u8(&mut self) -> Result<u8, CodecErr> {
        let b = *self
            .bytes
            .get(self.pos)
            .ok_or(CodecErr("Unexpected EOF reading u8"))?;
        self.pos += 1;
        Ok(b)
    }

    fn read_slice(&mut self, n: usize) -> Result<&'a [u8], CodecErr> {
        let end = self.pos.checked_add(n).ok_or(CodecErr("Length overflow"))?;
        if end > self.bytes.len() {
            return Err(CodecErr("Unexpected EOF reading slice"));
        }
        let s = &self.bytes[self.pos..end];
        self.pos = end;
        Ok(s)
    }

    fn read_u32(&mut self) -> Result<usize, CodecErr> {
        let raw = self.read_slice(4)?;
        let n = u32::from_be_bytes([raw[0], raw[1], raw[2], raw[3]]);
        usize::try_from(n).map_err(|_| CodecErr("u32 does not fit usize"))
    }

    fn read_i64(&mut self) -> Result<i64, CodecErr> {
        let raw = self.read_slice(8)?;
        Ok(i64::from_be_bytes([
            raw[0], raw[1], raw[2], raw[3], raw[4], raw[5], raw[6], raw[7],
        ]))
    }

    fn read_str(&mut self) -> Result<String, CodecErr> {
        let len = self.read_u32()?;
        if len > SOURCE_BYTES_MAX {
            return Err(CodecErr("String exceeds max canonical size"));
        }
        let raw = self.read_slice(len)?;
        std::str::from_utf8(raw)
            .map(String::from)
            .map_err(|_| CodecErr("Invalid UTF-8 in canonical bytes"))
    }

    fn read_len(&mut self, cap: usize) -> Result<usize, CodecErr> {
        let n = self.read_u32()?;
        if n > cap {
            return Err(CodecErr("Canonical collection count exceeds bound"));
        }
        Ok(n)
    }

    fn finish(&self) -> Result<(), CodecErr> {
        if self.pos != self.bytes.len() {
            Err(CodecErr("Trailing unconsumed canonical bytes"))
        } else {
            Ok(())
        }
    }

    fn read_ty(&mut self, depth: usize) -> Result<Ty, CodecErr> {
        if depth > TY_DEPTH_MAX {
            return Err(CodecErr("Canonical Ty nesting exceeds limit"));
        }
        match self.read_u8()? {
            TY_INT => Ok(Ty::Int),
            TY_BOOL => Ok(Ty::Bool),
            3 => Ok(Ty::Str),
            4 => Ok(Ty::Bytes),
            5 => Ok(Ty::Budget),
            6 => Ok(Ty::Result(
                Box::new(self.read_ty(depth + 1)?),
                Box::new(self.read_ty(depth + 1)?),
            )),
            7 => Ok(Ty::List(Box::new(self.read_ty(depth + 1)?))),
            8 => Ok(Ty::Map(
                Box::new(self.read_ty(depth + 1)?),
                Box::new(self.read_ty(depth + 1)?),
            )),
            9 => Ok(Ty::Trusted(Box::new(self.read_ty(depth + 1)?))),
            10 => Ok(Ty::Untrusted(Box::new(self.read_ty(depth + 1)?))),
            11 => Ok(Ty::Pii(Box::new(self.read_ty(depth + 1)?))),
            12 => Ok(Ty::Record(self.read_nonempty_str()?)),
            13 => Ok(Ty::Enum(self.read_nonempty_str()?)),
            14 => Ok(Ty::Option(Box::new(self.read_ty(depth + 1)?))),
            _ => Err(CodecErr("Unknown canonical Ty tag")),
        }
    }

    fn read_nonempty_str(&mut self) -> Result<String, CodecErr> {
        let s = self.read_str()?;
        if s.is_empty() {
            return Err(CodecErr("Empty identifier in canonical bytes"));
        }
        Ok(s)
    }

    fn read_ir_list(
        &mut self,
        cap: usize,
        depth: usize,
        callees: &BTreeMap<String, String>,
    ) -> Result<Vec<IrExpr>, CodecErr> {
        let n = self.read_len(cap)?;
        let mut out = Vec::with_capacity(n);
        for _ in 0..n {
            out.push(self.read_ir(depth + 1, callees)?);
        }
        Ok(out)
    }

    fn read_match_ir(
        &mut self,
        depth: usize,
        callees: &BTreeMap<String, String>,
    ) -> Result<IrKind, CodecErr> {
        let scrutinee = Box::new(self.read_ir(depth + 1, callees)?);
        let n = self.read_len(ARMS_MAX)?;
        let mut arms = Vec::with_capacity(n);
        for _ in 0..n {
            let pat = match self.read_u8()? {
                1 => MatchPatIr::EnumVariant {
                    enum_name: self.read_nonempty_str()?,
                    variant: self.read_nonempty_str()?,
                },
                2 => MatchPatIr::Ok,
                3 => MatchPatIr::Err,
                4 => MatchPatIr::Some,
                5 => MatchPatIr::None,
                _ => return Err(CodecErr("Unknown canonical MatchPat tag")),
            };
            let body = self.read_ir(depth + 1, callees)?;
            arms.push(MatchArmIr { pat, body });
        }
        Ok(IrKind::Match { scrutinee, arms })
    }

    fn read_ir_compound(
        &mut self,
        tag: u8,
        depth: usize,
        callees: &BTreeMap<String, String>,
    ) -> Result<IrKind, CodecErr> {
        match tag {
            10 => self.read_match_ir(depth, callees),
            11 => Ok(IrKind::ForFold {
                start: Box::new(self.read_ir(depth + 1, callees)?),
                end: Box::new(self.read_ir(depth + 1, callees)?),
                fuel_max: self.read_i64()?,
                init: Box::new(self.read_ir(depth + 1, callees)?),
                step: Box::new(self.read_ir(depth + 1, callees)?),
            }),
            12 => {
                let name = self.read_nonempty_str()?;
                let n = self.read_len(FIELDS_MAX)?;
                let mut fields = Vec::with_capacity(n);
                for _ in 0..n {
                    let fname = self.read_nonempty_str()?;
                    let fexpr = self.read_ir(depth + 1, callees)?;
                    fields.push((fname, fexpr));
                }
                Ok(IrKind::RecordLit { name, fields })
            }
            13 => Ok(IrKind::FieldAccess {
                base: Box::new(self.read_ir(depth + 1, callees)?),
                field: self.read_nonempty_str()?,
            }),
            14 => Ok(IrKind::EnumLit {
                enum_name: self.read_nonempty_str()?,
                variant: self.read_nonempty_str()?,
            }),
            15 => Ok(IrKind::ResultOk(Box::new(
                self.read_ir(depth + 1, callees)?,
            ))),
            16 => Ok(IrKind::ResultErr(Box::new(
                self.read_ir(depth + 1, callees)?,
            ))),
            17 => {
                let op = BuiltinOp::from_tag(self.read_u8()?)
                    .ok_or(CodecErr("Unknown BuiltinOp tag"))?;
                let args = self.read_ir_list(PARAMS_MAX, depth, callees)?;
                Ok(IrKind::Builtin { op, args })
            }
            18 => {
                let callee_hash = self.read_nonempty_str()?;
                let args = self.read_ir_list(PARAMS_MAX, depth, callees)?;
                let callee_name = callees
                    .get(&callee_hash)
                    .cloned()
                    .unwrap_or_else(|| callee_hash.clone());
                Ok(IrKind::CallBrick {
                    callee_hash,
                    callee_name,
                    args,
                })
            }
            19 => Ok(IrKind::Hole {
                name: self.read_nonempty_str()?,
            }),
            20 => Ok(IrKind::OptionSome(Box::new(
                self.read_ir(depth + 1, callees)?,
            ))),
            21 => Ok(IrKind::OptionNone),
            _ => Err(CodecErr("Unknown canonical IrKind tag")),
        }
    }

    fn read_spend_limit(&mut self) -> Result<Option<i64>, CodecErr> {
        match self.read_u8()? {
            0 => Ok(None),
            1 => Ok(Some(self.read_i64()?)),
            _ => Err(CodecErr("Invalid spend_limit option byte")),
        }
    }

    fn read_field_bound(&mut self, is_int: bool) -> Result<Option<(i64, i64)>, CodecErr> {
        match self.read_u8()? {
            0 => Ok(None),
            1 => {
                let (lo, hi) = (self.read_i64()?, self.read_i64()?);
                if lo > hi || !is_int {
                    return Err(CodecErr("Invalid field range bound in canonical schema"));
                }
                Ok(Some((lo, hi)))
            }
            _ => Err(CodecErr("Invalid field bound tag in canonical schema")),
        }
    }

    fn read_bool(&mut self) -> Result<bool, CodecErr> {
        match self.read_u8()? {
            0 => Ok(false),
            1 => Ok(true),
            _ => Err(CodecErr("Invalid canonical Bool byte")),
        }
    }

    fn read_binary<T>(
        &mut self,
        child: impl Fn(&mut Self) -> Result<T, CodecErr>,
    ) -> Result<(BinOp, T, T), CodecErr> {
        let op = BinOp::from_tag(self.read_u8()?).ok_or(CodecErr("Unknown BinOp tag"))?;
        let left = child(self)?;
        let right = child(self)?;
        Ok((op, left, right))
    }

    fn read_ir(
        &mut self,
        depth: usize,
        callees: &BTreeMap<String, String>,
    ) -> Result<IrExpr, CodecErr> {
        if depth > EXPR_DEPTH_MAX {
            return Err(CodecErr("Canonical IrExpr nesting exceeds EXPR_DEPTH_MAX"));
        }
        self.nodes += 1;
        if self.nodes > AST_NODES_MAX {
            return Err(CodecErr(
                "Canonical IrExpr node count exceeds AST_NODES_MAX",
            ));
        }
        let ty = self.read_ty(0)?;
        let tag = self.read_u8()?;
        let kind = match tag {
            IR_INT => IrKind::IntLit(self.read_i64()?),
            IR_BOOL => IrKind::BoolLit(self.read_bool()?),
            3 => IrKind::StrLit(self.read_str()?),
            4 => {
                let n = self.read_len(SOURCE_BYTES_MAX)?;
                IrKind::BytesLit(self.read_slice(n)?.to_vec())
            }
            IR_VAR => IrKind::Var(self.read_u32()?),
            6 => {
                let op = UnOp::from_tag(self.read_u8()?).ok_or(CodecErr("Unknown UnOp tag"))?;
                IrKind::Unary {
                    op,
                    expr: Box::new(self.read_ir(depth + 1, callees)?),
                }
            }
            IR_BINARY => {
                let (op, left, right) =
                    self.read_binary(|cur| cur.read_ir(depth + 1, callees).map(Box::new))?;
                IrKind::Binary { op, left, right }
            }
            IR_LET => IrKind::Let {
                value: Box::new(self.read_ir(depth + 1, callees)?),
                body: Box::new(self.read_ir(depth + 1, callees)?),
            },
            IR_IF => IrKind::If {
                cond: Box::new(self.read_ir(depth + 1, callees)?),
                then_br: Box::new(self.read_ir(depth + 1, callees)?),
                else_br: Box::new(self.read_ir(depth + 1, callees)?),
            },
            other => self.read_ir_compound(other, depth, callees)?,
        };
        Ok(IrExpr::synth(ty, kind))
    }
}

fn decode_ty_inner(bytes: &[u8]) -> Result<Ty, CodecErr> {
    let mut cur = Cursor::new(bytes);
    let ty = cur.read_ty(0)?;
    cur.finish()?;
    Ok(ty)
}

pub fn decode_ty(bytes: &[u8]) -> Result<Ty, MirageError> {
    decode_ty_inner(bytes).map_err(CodecErr::into_mirage)
}

fn decode_ir_inner(bytes: &[u8]) -> Result<IrExpr, CodecErr> {
    let mut cur = Cursor::new(bytes);
    let empty = BTreeMap::new();
    let ir = cur.read_ir(0, &empty)?;
    cur.finish()?;
    Ok(ir)
}

pub fn decode_ir(bytes: &[u8]) -> Result<IrExpr, MirageError> {
    decode_ir_inner(bytes).map_err(CodecErr::into_mirage)
}

pub fn decode_brick_bytes(
    bytes: &[u8],
    callees: &BTreeMap<String, String>,
) -> Result<DecodedBrickBody, MirageError> {
    decode_brick_inner(bytes, callees).map_err(CodecErr::into_mirage)
}

fn decode_brick_inner(
    bytes: &[u8],
    callees: &BTreeMap<String, String>,
) -> Result<DecodedBrickBody, CodecErr> {
    let mut cur = Cursor::new(bytes);
    let pcount = cur.read_len(PARAMS_MAX)?;
    let mut param_types = Vec::with_capacity(pcount);
    for _ in 0..pcount {
        param_types.push(cur.read_ty(0)?);
    }
    let return_ty = cur.read_ty(0)?;
    let requires = cur.read_ir_list(CLAUSES_MAX, 0, callees)?;
    let ensures = cur.read_ir_list(CLAUSES_MAX, 0, callees)?;
    let spend_limit = cur.read_spend_limit()?;
    let body = cur.read_ir(0, callees)?;
    cur.finish()?;
    Ok(DecodedBrickBody {
        param_types,
        return_ty,
        contract: BrickContract {
            requires,
            ensures,
            spend_limit,
        },
        body,
    })
}

pub fn decode_canonical_brick(
    bytes: &[u8],
    expected_hash: &str,
    labels: &BrickLabels,
) -> Result<CanonicalBrick, MirageError> {
    let actual_hash = domain_hash_hex("mirage.brick.v1", bytes);
    if actual_hash != expected_hash {
        return Err(MirageError::new(
            "C012_HASH_MISMATCH",
            format!("CAS brick hash mismatch: expected {expected_hash}, got {actual_hash}"),
        ));
    }
    let decoded = decode_brick_bytes(bytes, &labels.callee_names)?;
    if labels.name.is_empty() || labels.param_names.len() != decoded.param_types.len() {
        return Err(MirageError::new(
            "C011_LABEL_DECODE",
            "Brick label sidecar mismatches canonical arity",
        ));
    }
    Ok(CanonicalBrick::finalize(
        labels.name.clone(),
        labels.param_names.clone(),
        decoded.param_types,
        decoded.return_ty,
        decoded.contract,
        decoded.body,
    )
    .with_local_names(labels.local_names.clone())
    .with_privileged_sink(labels.uses_privileged_sink))
}

pub fn decode_schema_bytes(bytes: &[u8]) -> Result<Schema, MirageError> {
    decode_schema_inner(bytes).map_err(CodecErr::into_mirage)
}

fn decode_schema_inner(bytes: &[u8]) -> Result<Schema, CodecErr> {
    let mut cur = Cursor::new(bytes);
    let mut schema = Schema::default();
    let ecount = cur.read_len(ENUMS_MAX)?;
    for _ in 0..ecount {
        let name = cur.read_nonempty_str()?;
        if schema
            .enums
            .last_key_value()
            .is_some_and(|(prev, _)| prev >= &name)
        {
            return Err(CodecErr("Canonical schema enums must be strictly ordered"));
        }
        let vcount = cur.read_len(VARIANTS_MAX)?;
        if vcount == 0 {
            return Err(CodecErr("Enum cannot have zero variants"));
        }
        let mut variants = Vec::with_capacity(vcount);
        for _ in 0..vcount {
            variants.push(cur.read_nonempty_str()?);
        }
        schema.add_enum(EnumDef::new(name, variants));
    }
    let rcount = cur.read_len(RECORDS_MAX)?;
    for _ in 0..rcount {
        let name = cur.read_nonempty_str()?;
        if schema
            .records
            .last_key_value()
            .is_some_and(|(prev, _)| prev >= &name)
        {
            return Err(CodecErr(
                "Canonical schema records must be strictly ordered",
            ));
        }
        let fcount = cur.read_len(FIELDS_MAX)?;
        let mut fields = Vec::with_capacity(fcount);
        let mut bounds = BTreeMap::new();
        for _ in 0..fcount {
            let fname = cur.read_nonempty_str()?;
            let fty = cur.read_ty(0)?;
            let range = cur.read_field_bound(matches!(fty, Ty::Int))?;
            if fields.iter().any(|(key, _)| key == &fname) && bounds.get(&fname) != range.as_ref() {
                return Err(CodecErr("Conflicting bounds for repeated field"));
            }
            if let Some(bound) = range {
                bounds.insert(fname.clone(), bound);
            }
            fields.push((fname, fty));
        }
        schema.add_record(RecordDef::with_bounds(name, fields, bounds));
    }
    cur.finish()?;
    Ok(schema)
}

#[cfg(kani)]
mod kani_proofs {
    use super::*;

    #[kani::proof]
    fn proof_op_tags_bijective() {
        let t: u8 = kani::any();
        if let Some(op) = BinOp::from_tag(t) {
            assert_eq!(op.tag(), t);
        }
        if let Some(op) = UnOp::from_tag(t) {
            assert_eq!(op.tag(), t);
        }
        if let Some(op) = BuiltinOp::from_tag(t) {
            assert_eq!(op.tag(), t);
        }
    }

    #[kani::proof]
    fn proof_cursor_primitives_no_panic() {
        let data: [u8; 16] = kani::any();
        let len: usize = kani::any();
        kani::assume(len <= 16);
        let req: usize = kani::any();
        let mut cur = Cursor::new(&data[..len]);
        let _ = cur.read_u8();
        let _ = cur.read_u32();
        let _ = cur.read_i64();
        let _ = cur.read_slice(req);
        let _ = cur.finish();
    }

    #[kani::proof]
    fn proof_u32_i64_wire_roundtrip() {
        let u: u32 = kani::any();
        let n: i64 = kani::any();
        let mut buf = [0u8; 12];
        buf[0..4].copy_from_slice(&u.to_be_bytes());
        buf[4..12].copy_from_slice(&n.to_be_bytes());
        let mut cur = Cursor::new(&buf);
        assert_eq!(cur.read_u32().expect("u32"), u as usize);
        assert_eq!(cur.read_i64().expect("i64"), n);
        assert!(cur.finish().is_ok());
    }

    #[kani::proof]
    fn proof_cursor_read_len_enforces_cap() {
        let data: [u8; 4] = kani::any();
        let cap: usize = kani::any();
        let mut cur = Cursor::new(&data);
        if let Ok(n) = cur.read_len(cap) {
            assert!(n <= cap);
        }
    }

    #[kani::proof]
    #[kani::unwind(4)]
    fn proof_wire_str_roundtrip() {
        let b0: u8 = kani::any();
        let b1: u8 = kani::any();
        kani::assume(b0 >= b'a' && b0 <= b'z');
        kani::assume(b1 >= b'a' && b1 <= b'z');
        let buf = [0u8, 0, 0, 2, b0, b1];
        let mut cur = Cursor::new(&buf);
        let decoded = cur.read_nonempty_str().expect("wire ascii str decodes");
        let out = decoded.as_bytes();
        assert_eq!(out.len(), 2);
        assert_eq!(out[0], b0);
        assert_eq!(out[1], b1);
        assert!(cur.finish().is_ok());
    }

    #[kani::proof]
    #[kani::unwind(6)]
    fn proof_cursor_read_str_arbitrary_bytes_no_panic() {
        let data: [u8; 8] = kani::any();
        let len: usize = kani::any();
        kani::assume(len <= 8);
        let mut cur = Cursor::new(&data[..len]);
        let _ = cur.read_nonempty_str();
    }
}

#[cfg(kani)]
pub mod roundtrip;

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn nested_types_and_depth_limit() {
        let mut ty = Ty::Map(Box::new(Ty::Str), Box::new(Ty::Option(Box::new(Ty::Bool))));
        for depth in 2..=TY_DEPTH_MAX + 1 {
            let mut bytes = Vec::new();
            encode_ty(&mut bytes, &ty);
            if depth > TY_DEPTH_MAX {
                assert_eq!(decode_ty(&bytes).unwrap_err().code, "C010_CODEC_DECODE");
                break;
            }
            let decoded = decode_ty(&bytes).unwrap();
            assert_eq!(decoded, ty);
            let mut again = Vec::new();
            encode_ty(&mut again, &decoded);
            assert_eq!(again, bytes);
            for end in 0..bytes.len() {
                assert_eq!(
                    decode_ty(&bytes[..end]).unwrap_err().code,
                    "C010_CODEC_DECODE"
                );
            }
            again.push(0);
            assert_eq!(decode_ty(&again).unwrap_err().code, "C010_CODEC_DECODE");
            ty = Ty::Result(Box::new(Ty::Int), Box::new(ty));
        }
    }

    #[test]
    fn expression_depth_and_invalid_payloads() {
        let mut bytes = [2, 6, 2].repeat(EXPR_DEPTH_MAX);
        bytes.extend_from_slice(&[2, 2, 0]);
        let decoded = decode_ir(&bytes).unwrap();
        let mut again = Vec::new();
        encode_ir(&mut again, &decoded);
        assert_eq!(again, bytes);
        let too_deep = [&[2, 6, 2][..], &bytes].concat();
        assert_eq!(decode_ir(&too_deep).unwrap_err().code, "C010_CODEC_DECODE");
        for bad in [0, 14, 255] {
            let data = [2, 7, bad, 2, 2, 0, 2, 2, 1];
            assert_eq!(decode_ir(&data).unwrap_err().code, "C010_CODEC_DECODE");
        }
        for bad in [2, 128, 255] {
            let data = [2, 7, 12, 2, 2, 1, 2, 2, bad];
            assert_eq!(decode_ir(&data).unwrap_err().code, "C010_CODEC_DECODE");
        }
    }
}

#[cfg(any(test, kani))]
pub mod scoped;
