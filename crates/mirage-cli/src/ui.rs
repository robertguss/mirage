use crate::http::{HttpRequest, HttpResponse, parse_http_request, write_http_response};
use crate::serve::validate_bind_auth;
use crate::ui_api::{dispatch_api, json_resp};
use mirage_core::error::MirageError;
use std::io::{self, Write};
use std::net::{TcpListener, TcpStream};
use std::path::{Path, PathBuf};
use std::sync::Arc;
use std::sync::atomic::{AtomicUsize, Ordering};
use std::thread;
use std::time::Duration;

const INDEX_HTML: &str = include_str!("ui_assets/index.html");
const APP_CSS: &str = include_str!("ui_assets/app.css");
const APP_JS: &str = include_str!("ui_assets/app.js");
const FAVICON_SVG: &str = include_str!("ui_assets/favicon.svg");
const MAX_UI_WORKERS: usize = 16;

struct WorkerGuard(Arc<AtomicUsize>);

impl Drop for WorkerGuard {
    fn drop(&mut self) {
        self.0.fetch_sub(1, Ordering::AcqRel);
    }
}

fn ct_eq(a: &[u8], b: &[u8]) -> bool {
    if a.len() != b.len() {
        return false;
    }
    let mut diff = 0u8;
    for (&x, &y) in a.iter().zip(b.iter()) {
        diff |= x ^ y;
    }
    diff == 0
}

fn authorize_ui_api(req: &HttpRequest, admin_token: Option<&str>) -> Option<HttpResponse> {
    if !req.path.starts_with("/api/") {
        return None;
    }
    let expected = admin_token.filter(|t| !t.is_empty())?;
    let provided = req.headers.get("x-mirage-admin-token").map(String::as_str);
    if provided.is_some_and(|tok| ct_eq(tok.as_bytes(), expected.as_bytes())) {
        return None;
    }
    Some(json_resp(
        401,
        MirageError::new(
            "SRV401_UNAUTHORIZED",
            "Missing or invalid X-Mirage-Admin-Token header",
        )
        .to_json(),
    ))
}

fn check_json_post(req: &HttpRequest) -> Option<HttpResponse> {
    if req.method != "POST" || !req.path.starts_with("/api/") {
        return None;
    }
    let ct = req
        .headers
        .get("content-type")
        .map(String::as_str)
        .unwrap_or("");
    if ct.to_ascii_lowercase().starts_with("application/json") {
        return None;
    }
    Some(json_resp(
        400,
        MirageError::new(
            "UI001_CONTENT_TYPE",
            "POST requests to /api/* must include Content-Type: application/json",
        )
        .to_json(),
    ))
}

fn static_asset(req: &HttpRequest) -> Option<HttpResponse> {
    if req.method != "GET" {
        return None;
    }
    match req.path.as_str() {
        "/" | "/index.html" => Some(HttpResponse::asset(
            "text/html; charset=utf-8",
            INDEX_HTML.to_string(),
        )),
        "/app.css" => Some(HttpResponse::asset(
            "text/css; charset=utf-8",
            APP_CSS.to_string(),
        )),
        "/app.js" => Some(HttpResponse::asset(
            "application/javascript; charset=utf-8",
            APP_JS.to_string(),
        )),
        "/favicon.ico" => Some(HttpResponse::asset(
            "image/svg+xml",
            FAVICON_SVG.to_string(),
        )),
        _ => None,
    }
}

pub fn handle_ui_request(dir: &Path, req: &HttpRequest, admin_token: Option<&str>) -> HttpResponse {
    if let Some(asset) = static_asset(req) {
        return asset;
    }
    if let Some(resp) = authorize_ui_api(req, admin_token) {
        return resp;
    }
    if let Some(resp) = check_json_post(req) {
        return resp;
    }
    if let Some(resp) = dispatch_api(dir, req) {
        return resp;
    }
    json_resp(
        404,
        MirageError::new(
            "SRV404_ROUTE",
            format!("Unknown route {} {}", req.method, req.path),
        )
        .to_json(),
    )
}

fn serve_connection(mut stream: TcpStream, dir: PathBuf, admin_token: Option<String>) {
    let _ = stream.set_read_timeout(Some(Duration::from_secs(2)));
    let _ = stream.set_write_timeout(Some(Duration::from_secs(5)));
    let Some(req) = parse_http_request(&mut stream) else {
        return;
    };
    let resp = handle_ui_request(&dir, &req, admin_token.as_deref());
    write_http_response(&mut stream, &resp);
}

fn ensure_initialized(dir: &Path) -> Result<(), MirageError> {
    let mdir = dir.join(".mirage");
    if mdir.join("facts.jsonl").exists() || mdir.join("world.json").exists() {
        return Ok(());
    }
    Err(MirageError::new(
        "M003_NOT_INITIALIZED",
        format!(
            "No .mirage/facts.jsonl or .mirage/world.json in {}. Run 'mirage memory init {}' first.",
            dir.display(),
            dir.display()
        ),
    ))
}

pub fn run_ui(
    dir: &Path,
    host: &str,
    port: u16,
    admin_token: Option<String>,
) -> Result<(), MirageError> {
    validate_bind_auth(host, admin_token.as_deref())?;
    ensure_initialized(dir)?;
    let listener = TcpListener::bind(format!("{host}:{port}"))
        .map_err(|e| MirageError::new("SRV002_BIND", format!("Bind {host}:{port} failed: {e}")))?;
    let local = listener
        .local_addr()
        .map_err(|e| MirageError::new("SRV002_BIND", format!("local_addr failed: {e}")))?;
    println!("MIRAGE_UI_READY http://{}:{}", host, local.port());
    let _ = io::stdout().flush();
    let active = Arc::new(AtomicUsize::new(0));
    let dir_buf = dir.to_path_buf();
    for mut stream in listener.incoming().flatten() {
        let prev = active.fetch_add(1, Ordering::AcqRel);
        if prev >= MAX_UI_WORKERS {
            active.fetch_sub(1, Ordering::AcqRel);
            let resp = json_resp(
                503,
                MirageError::new("UI503_BUSY", "Too many concurrent requests").to_json(),
            );
            write_http_response(&mut stream, &resp);
            continue;
        }
        let guard = WorkerGuard(Arc::clone(&active));
        let d = dir_buf.clone();
        let tok = admin_token.clone();
        thread::spawn(move || {
            let _guard = guard;
            serve_connection(stream, d, tok);
        });
    }
    Ok(())
}
