use super::*;

#[kani::proof]
fn reverse_operation_tags() {
    let bin: BinOp = kani::any();
    let unary: UnOp = kani::any();
    let builtin: BuiltinOp = kani::any();
    assert_eq!(BinOp::from_tag(bin.tag()), Some(bin));
    assert_eq!(UnOp::from_tag(unary.tag()), Some(unary));
    assert_eq!(BuiltinOp::from_tag(builtin.tag()), Some(builtin));
}

pub type Pair = (BinOp, bool, bool);
pub type Tree = (BinOp, Pair, Pair);

fn write_leaf(buf: &mut Vec<u8>, b: &bool) {
    buf.push(TY_BOOL);
    encode_bool(buf, *b);
}

fn write_pair(buf: &mut Vec<u8>, pair: &Pair) {
    buf.push(TY_BOOL);
    encode_binary(buf, pair.0, &pair.1, &pair.2, write_leaf);
}

fn write_tree(tree: &Tree) -> Vec<u8> {
    let mut buf = Vec::with_capacity(21);
    buf.push(TY_BOOL);
    encode_binary(&mut buf, tree.0, &tree.1, &tree.2, write_pair);
    buf
}

fn read_leaf(cur: &mut Cursor<'_>) -> Result<bool, CodecErr> {
    assert_eq!(cur.read_u8()?, TY_BOOL);
    assert_eq!(cur.read_u8()?, IR_BOOL);
    cur.read_bool()
}

fn read_pair(cur: &mut Cursor<'_>) -> Result<Pair, CodecErr> {
    assert_eq!(cur.read_u8()?, TY_BOOL);
    assert_eq!(cur.read_u8()?, IR_BINARY);
    cur.read_binary(read_leaf)
}

fn read_tree(buf: &[u8]) -> Result<Tree, CodecErr> {
    let mut cur = Cursor::new(buf);
    assert_eq!(cur.read_u8()?, TY_BOOL);
    assert_eq!(cur.read_u8()?, IR_BINARY);
    let tree = cur.read_binary(read_pair)?;
    cur.finish()?;
    Ok(tree)
}

pub fn roundtrip_tree(tree: &Tree) -> Tree {
    read_tree(&write_tree(tree)).unwrap()
}

#[kani::proof]
#[kani::unwind(22)]
fn binary_tree_roundtrip() {
    let tree: Tree = kani::any();
    let bytes = write_tree(&tree);
    assert_eq!(bytes.len(), 21);
    let decoded = read_tree(&bytes).unwrap();
    assert_eq!(decoded, tree);
    assert_eq!(write_tree(&decoded), bytes);
    kani::cover!(decoded.1 != decoded.2);
}

#[kani::proof]
fn binary_tree_framing() {
    let [x, y, z, a, b, c, d, extra]: [u8; 8] = kani::any();
    let data = [
        2, 7, x, 2, 7, y, 2, 2, a, 2, 2, b, 2, 7, z, 2, 2, c, 2, 2, d, extra,
    ];
    let len: usize = kani::any();
    kani::assume(len <= data.len());
    let valid_ops = (1..=13).contains(&x) && (1..=13).contains(&y) && (1..=13).contains(&z);
    let valid_bits = a <= 1 && b <= 1 && c <= 1 && d <= 1;
    let decoded = read_tree(&data[..len]);
    assert_eq!(decoded.is_ok(), len == 21 && valid_ops && valid_bits);
    kani::cover!(decoded.is_ok());
    kani::cover!(len == 22 && valid_ops && valid_bits && decoded.is_err());
    kani::cover!(len == 21 && valid_ops && !valid_bits && decoded.is_err());
}
