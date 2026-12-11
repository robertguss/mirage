use crate::ir::{BrickContract, IrExpr, IrKind, MatchPatIr};
use crate::types::{Schema, Ty};
use mirage_core::sha256::domain_hash_hex;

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
        Ty::Int => buf.push(1),
        Ty::Bool => buf.push(2),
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
    }
}

fn encode_ir_list(buf: &mut Vec<u8>, items: &[IrExpr]) {
    push_u32(buf, items.len());
    for item in items {
        encode_ir(buf, item);
    }
}

fn encode_match_ir(buf: &mut Vec<u8>, scrutinee: &IrExpr, arms: &[crate::ir::MatchArmIr]) {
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
        }
        encode_ir(buf, &arm.body);
    }
}

fn encode_ir_compound(buf: &mut Vec<u8>, kind: &IrKind) {
    match kind {
        IrKind::Match { scrutinee, arms } => encode_match_ir(buf, scrutinee, arms),
        IrKind::ForFold { start, end, fuel_max, init, step } => {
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
        IrKind::CallBrick { callee_hash, args, .. } => {
            buf.push(18);
            push_str(buf, callee_hash);
            encode_ir_list(buf, args);
        }
        IrKind::Hole { name } => {
            buf.push(19);
            push_str(buf, name);
        }
        _ => unreachable!(),
    }
}

pub fn encode_ir(buf: &mut Vec<u8>, expr: &IrExpr) {
    encode_ty(buf, &expr.ty);
    match &expr.kind {
        IrKind::IntLit(v) => {
            buf.push(1);
            buf.extend_from_slice(&v.to_be_bytes());
        }
        IrKind::BoolLit(b) => {
            buf.push(2);
            buf.push(u8::from(*b));
        }
        IrKind::StrLit(s) => {
            buf.push(3);
            push_str(buf, s);
        }
        IrKind::BytesLit(bs) => {
            buf.push(4);
            push_u32(buf, bs.len());
            buf.extend_from_slice(bs);
        }
        IrKind::Var(idx) => {
            buf.push(5);
            push_u32(buf, *idx);
        }
        IrKind::Unary { op, expr } => {
            buf.push(6);
            buf.push(op.tag());
            encode_ir(buf, expr);
        }
        IrKind::Binary { op, left, right } => {
            buf.push(7);
            buf.push(op.tag());
            encode_ir(buf, left);
            encode_ir(buf, right);
        }
        IrKind::Let { value, body } => {
            buf.push(8);
            encode_ir(buf, value);
            encode_ir(buf, body);
        }
        IrKind::If { cond, then_br, else_br } => {
            buf.push(9);
            encode_ir(buf, cond);
            encode_ir(buf, then_br);
            encode_ir(buf, else_br);
        }
        other => encode_ir_compound(buf, other),
    }
}

pub fn compute_brick_hash(
    param_types: &[Ty],
    return_ty: &Ty,
    contract: &BrickContract,
    body: &IrExpr,
) -> (String, usize) {
    let mut buf = Vec::with_capacity(512);
    push_u32(&mut buf, param_types.len());
    for pt in param_types {
        encode_ty(&mut buf, pt);
    }
    encode_ty(&mut buf, return_ty);
    encode_ir_list(&mut buf, &contract.requires);
    encode_ir_list(&mut buf, &contract.ensures);
    match contract.spend_limit {
        Some(lim) => {
            buf.push(1);
            buf.extend_from_slice(&lim.to_be_bytes());
        }
        None => buf.push(0),
    }
    encode_ir(&mut buf, body);
    let len = buf.len();
    let hash = domain_hash_hex("mirage.brick.v1", &buf);
    (hash, len)
}

pub fn compute_schema_hash(schema: &Schema) -> String {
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
            match rec.field_bounds.get(fname) {
                Some((lo, hi)) => {
                    buf.push(1);
                    buf.extend_from_slice(&lo.to_be_bytes());
                    buf.extend_from_slice(&hi.to_be_bytes());
                }
                None => buf.push(0),
            }
        }
    }
    domain_hash_hex("mirage.schema.v1", &buf)
}
