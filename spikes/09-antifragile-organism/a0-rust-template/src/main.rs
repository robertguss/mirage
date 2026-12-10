use escrow_vault_a0::dispatch::dispatch_api;
use escrow_vault_a0::http::{parse_http_request, write_http_response};
use escrow_vault_a0::state::genesis_state;
use std::net::TcpListener;

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let host = args.iter().position(|a| a == "--host").and_then(|i| args.get(i + 1)).map(String::as_str).unwrap_or("127.0.0.1");
    let port: u16 = args.iter().position(|a| a == "--port").and_then(|i| args.get(i + 1)).and_then(|s| s.parse().ok()).unwrap_or(18902);
    let mut state = genesis_state();
    let listener = TcpListener::bind(format!("{host}:{port}")).expect("bind a0 server");
    let local = listener.local_addr().unwrap();
    println!("A0_HOST_READY http://{}:{}", host, local.port());
    for stream in listener.incoming().flatten() {
        let mut s = stream;
        let Some(req) = parse_http_request(&mut s) else {
            continue;
        };
        let resp = dispatch_api(&mut state, &req);
        write_http_response(&mut s, &resp);
    }
}
