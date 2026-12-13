use super::*;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Program {
    pub limit: Option<i64>,
    pub value: i64,
    pub condition: bool,
    pub op: BinOp,
    pub left: usize,
    pub right: usize,
    pub fallback: usize,
}

fn write_var(buf: &mut Vec<u8>, index: &usize) {
    buf.push(TY_INT);
    encode_var(buf, *index);
}

fn read_var(cur: &mut Cursor<'_>) -> Result<usize, CodecErr> {
    assert_eq!(cur.read_u8()?, TY_INT);
    assert_eq!(cur.read_u8()?, IR_VAR);
    cur.read_u32()
}

fn write_program(p: Program) -> Vec<u8> {
    let mut buf = Vec::with_capacity(61);
    push_u32(&mut buf, 1);
    buf.push(TY_INT);
    buf.push(TY_INT);
    push_u32(&mut buf, 0);
    push_u32(&mut buf, 0);
    encode_spend_limit(&mut buf, p.limit);
    buf.push(TY_INT);
    buf.push(IR_LET);
    buf.push(TY_INT);
    encode_int(&mut buf, p.value);
    buf.push(TY_INT);
    buf.push(IR_IF);
    buf.push(TY_BOOL);
    encode_bool(&mut buf, p.condition);
    buf.push(TY_INT);
    encode_binary(&mut buf, p.op, &p.left, &p.right, write_var);
    write_var(&mut buf, &p.fallback);
    buf
}

fn read_program(bytes: &[u8]) -> Result<Program, CodecErr> {
    let mut cur = Cursor::new(bytes);
    assert_eq!(cur.read_len(PARAMS_MAX)?, 1);
    assert_eq!(cur.read_u8()?, TY_INT);
    assert_eq!(cur.read_u8()?, TY_INT);
    assert_eq!(cur.read_len(CLAUSES_MAX)?, 0);
    assert_eq!(cur.read_len(CLAUSES_MAX)?, 0);
    let limit = cur.read_spend_limit()?;
    assert_eq!(cur.read_u8()?, TY_INT);
    assert_eq!(cur.read_u8()?, IR_LET);
    assert_eq!(cur.read_u8()?, TY_INT);
    assert_eq!(cur.read_u8()?, IR_INT);
    let value = cur.read_i64()?;
    assert_eq!(cur.read_u8()?, TY_INT);
    assert_eq!(cur.read_u8()?, IR_IF);
    assert_eq!(cur.read_u8()?, TY_BOOL);
    assert_eq!(cur.read_u8()?, IR_BOOL);
    let condition = cur.read_bool()?;
    assert_eq!(cur.read_u8()?, TY_INT);
    assert_eq!(cur.read_u8()?, IR_BINARY);
    let (op, left, right) = cur.read_binary(read_var)?;
    let fallback = read_var(&mut cur)?;
    cur.finish()?;
    Ok(Program {
        limit,
        value,
        condition,
        op,
        left,
        right,
        fallback,
    })
}

pub fn roundtrip_program(p: Program) -> Program {
    let bytes = write_program(p);
    assert_eq!(bytes.len(), if p.limit.is_some() { 61 } else { 53 });
    let decoded = read_program(&bytes).unwrap();
    assert_eq!(decoded, p);
    decoded
}

#[cfg(kani)]
#[kani::proof]
#[kani::unwind(4)]
fn optional_field_bound() {
    let (lo, hi): (i64, i64) = kani::any();
    let is_int: bool = kani::any();
    let bound = if kani::any() { Some((lo, hi)) } else { None };
    let mut buf = Vec::with_capacity(17);
    encode_field_bound(&mut buf, bound);
    let mut cur = Cursor::new(&buf);
    let result = cur.read_field_bound(is_int);
    if bound.is_none() || (is_int && lo <= hi) {
        assert_eq!(result.unwrap(), bound);
        assert!(cur.finish().is_ok());
    } else {
        assert!(result.is_err());
    }
    kani::cover!(bound.is_some() && is_int && lo == i64::MIN && hi == i64::MAX);
    kani::cover!(bound.is_some() && !is_int && lo <= hi);
    kani::cover!(bound.is_some() && is_int && lo > hi);
}

#[cfg(kani)]
#[kani::proof]
fn optional_payload_framing() {
    let data: [u8; 18] = kani::any();
    let len: usize = kani::any();
    kani::assume(len <= data.len());
    let is_int: bool = kani::any();
    let lo = i64::from_be_bytes(data[1..9].try_into().unwrap());
    let hi = i64::from_be_bytes(data[9..17].try_into().unwrap());
    let absent = data[0] == 0 && len == 1;
    let limit = data[0] == 1 && len == 9;
    let range = data[0] == 1 && len == 17 && is_int && lo <= hi;
    let mut cur = Cursor::new(&data[..len]);
    let spend = cur.read_spend_limit();
    assert_eq!(spend.is_ok() && cur.finish().is_ok(), absent || limit);
    if limit {
        assert_eq!(spend.unwrap(), Some(lo));
    }
    let mut cur = Cursor::new(&data[..len]);
    let bound = cur.read_field_bound(is_int);
    assert_eq!(bound.is_ok() && cur.finish().is_ok(), absent || range);
    if range {
        assert_eq!(bound.unwrap(), Some((lo, hi)));
    }
    kani::cover!(absent);
    kani::cover!(limit);
    kani::cover!(range);
}

#[cfg(test)]
fn program_body(p: Program) -> IrExpr {
    let var = |i| Box::new(IrExpr::synth(Ty::Int, IrKind::Var(i)));
    let sum = IrExpr::synth(
        Ty::Int,
        IrKind::Binary {
            op: p.op,
            left: var(p.left),
            right: var(p.right),
        },
    );
    let branch = IrExpr::synth(
        Ty::Int,
        IrKind::If {
            cond: Box::new(IrExpr::synth(Ty::Bool, IrKind::BoolLit(p.condition))),
            then_br: Box::new(sum),
            else_br: var(p.fallback),
        },
    );
    IrExpr::synth(
        Ty::Int,
        IrKind::Let {
            value: Box::new(IrExpr::synth(Ty::Int, IrKind::IntLit(p.value))),
            body: Box::new(branch),
        },
    )
}

#[test]
fn fixed_brick_matches_full_codec() {
    for bits in 0..64 {
        let p = Program {
            limit: (bits & 1 != 0).then_some(i64::MAX),
            value: i64::MIN,
            condition: bits & 2 != 0,
            op: if bits & 4 == 0 {
                BinOp::Add
            } else {
                BinOp::Sub
            },
            left: (bits >> 3) & 1,
            right: (bits >> 4) & 1,
            fallback: (bits >> 5) & 1,
        };
        assert_eq!(roundtrip_program(p), p);
        let bytes = write_program(p);
        let body = program_body(p);
        let contract = BrickContract {
            spend_limit: p.limit,
            ..Default::default()
        };
        assert_eq!(
            bytes,
            encode_brick_bytes(&[Ty::Int], &Ty::Int, &contract, &body)
        );
        let decoded = decode_brick_bytes(&bytes, &BTreeMap::new()).unwrap();
        assert_eq!(decoded.body, body);
        assert_eq!(decoded.contract, contract);
        assert_eq!(decoded.param_types, [Ty::Int]);
        assert_eq!(decoded.return_ty, Ty::Int);
        for len in 0..bytes.len() {
            assert_eq!(
                decode_brick_bytes(&bytes[..len], &BTreeMap::new())
                    .unwrap_err()
                    .code,
                "C010_CODEC_DECODE"
            );
        }
        let mut extra = bytes;
        extra.push(0);
        assert_eq!(
            decode_brick_bytes(&extra, &BTreeMap::new())
                .unwrap_err()
                .code,
            "C010_CODEC_DECODE"
        );
    }
}

#[test]
fn reject_schema_entries_that_would_be_reordered_or_overwritten() {
    for names in [["X", "X"], ["Z", "A"]] {
        for enums in [false, true] {
            let mut buf = Vec::new();
            push_u32(&mut buf, if enums { 2 } else { 0 });
            if !enums {
                push_u32(&mut buf, 2);
            }
            for name in names {
                push_str(&mut buf, name);
                push_u32(&mut buf, usize::from(enums));
                if enums {
                    push_str(&mut buf, "V");
                }
            }
            if enums {
                push_u32(&mut buf, 0);
            }
            assert_eq!(
                decode_schema_bytes(&buf).unwrap_err().code,
                "C010_CODEC_DECODE"
            );
        }
    }
}

#[test]
fn canonical_schema_with_bounds() {
    for bound in [
        None,
        Some((i64::MIN, i64::MAX)),
        Some((0, 0)),
        Some((-4, 9)),
    ] {
        let mut schema = Schema::default();
        for name in ["Z", "A"] {
            schema.add_enum(EnumDef::new(
                format!("{name}Kind"),
                vec!["Y".into(), "N".into()],
            ));
            let fields = vec![
                ("count".into(), Ty::Int),
                ("kind".into(), Ty::Enum(format!("{name}Kind"))),
            ];
            let bounds = bound.map(|b| ("count".into(), b)).into_iter().collect();
            schema.add_record(RecordDef::with_bounds(name, fields, bounds));
        }
        let mut bytes = encode_schema_bytes(&schema);
        let decoded = decode_schema_bytes(&bytes).unwrap();
        assert_eq!(decoded, schema);
        assert_eq!(encode_schema_bytes(&decoded), bytes);
        for len in 0..bytes.len() {
            assert_eq!(
                decode_schema_bytes(&bytes[..len]).unwrap_err().code,
                "C010_CODEC_DECODE"
            );
        }
        bytes.push(0);
        assert_eq!(
            decode_schema_bytes(&bytes).unwrap_err().code,
            "C010_CODEC_DECODE"
        );
    }
}

#[test]
fn reject_conflicting_bounds_for_the_same_field() {
    let mut data = Vec::new();
    push_u32(&mut data, 0);
    push_u32(&mut data, 1);
    push_str(&mut data, "R");
    push_u32(&mut data, 2);
    for range in [None, Some((0, 1))] {
        push_str(&mut data, "x");
        encode_ty(&mut data, &Ty::Int);
        encode_field_bound(&mut data, range);
    }
    assert_eq!(
        decode_schema_bytes(&data).unwrap_err().code,
        "C010_CODEC_DECODE"
    );
}

fn write_single_field_schema(bound: Option<(i64, i64)>) -> Vec<u8> {
    let mut bytes = Vec::with_capacity(40);
    push_u32(&mut bytes, 0);
    push_u32(&mut bytes, 1);
    push_str(&mut bytes, "R");
    push_u32(&mut bytes, 1);
    push_str(&mut bytes, "x");
    bytes.push(TY_INT);
    encode_field_bound(&mut bytes, bound);
    bytes
}

fn read_single_field_schema(bytes: &[u8]) -> Result<Option<(i64, i64)>, CodecErr> {
    let mut cur = Cursor::new(bytes);
    assert_eq!(cur.read_len(ENUMS_MAX)?, 0);
    assert_eq!(cur.read_len(RECORDS_MAX)?, 1);
    assert_eq!(cur.read_nonempty_str()?, "R");
    assert_eq!(cur.read_len(FIELDS_MAX)?, 1);
    assert_eq!(cur.read_nonempty_str()?, "x");
    assert_eq!(cur.read_u8()?, TY_INT);
    let bound = cur.read_field_bound(true)?;
    cur.finish()?;
    Ok(bound)
}

#[cfg(kani)]
#[kani::proof]
#[kani::unwind(4)]
fn bounded_schema() {
    let (lo, hi): (i64, i64) = kani::any();
    let bytes = write_single_field_schema(Some((lo, hi)));
    assert_eq!(bytes.len(), 40);
    let decoded = read_single_field_schema(&bytes);
    if lo <= hi {
        assert_eq!(decoded.unwrap(), Some((lo, hi)));
    } else {
        assert!(decoded.is_err());
    }
    kani::cover!(lo == hi);
    kani::cover!(lo > hi);
}

#[test]
fn single_field_matches_full_schema_codec() {
    for bound in [
        None,
        Some((i64::MIN, i64::MAX)),
        Some((-1, 1)),
        Some((0, 0)),
    ] {
        let bytes = write_single_field_schema(bound);
        assert_eq!(read_single_field_schema(&bytes).unwrap(), bound);
        let decoded = decode_schema_bytes(&bytes).unwrap();
        assert_eq!(decoded.records["R"].field_bound("x"), bound);
        assert_eq!(encode_schema_bytes(&decoded), bytes);
    }
    let invalid = write_single_field_schema(Some((1, 0)));
    assert_eq!(
        decode_schema_bytes(&invalid).unwrap_err().code,
        "C010_CODEC_DECODE"
    );
}
