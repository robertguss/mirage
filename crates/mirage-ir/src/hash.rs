use crate::codec::{encode_brick_bytes, encode_schema_bytes};
use crate::ir::{BrickContract, IrExpr};
use crate::types::{Schema, Ty};
use mirage_core::sha256::domain_hash_hex;

pub use crate::codec::{encode_ir, encode_ty};

pub fn compute_brick_hash(
    param_types: &[Ty],
    return_ty: &Ty,
    contract: &BrickContract,
    body: &IrExpr,
) -> (String, usize) {
    let buf = encode_brick_bytes(param_types, return_ty, contract, body);
    let len = buf.len();
    let hash = domain_hash_hex("mirage.brick.v1", &buf);
    (hash, len)
}

pub fn compute_schema_hash(schema: &Schema) -> String {
    let buf = encode_schema_bytes(schema);
    domain_hash_hex("mirage.schema.v1", &buf)
}
