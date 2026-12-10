//! Lifecycle of the Python sidecar.
//!
//! Protocol (see ARCHITECTURE.md §IPC):
//! 1. spawn `webyuz-backend --data-dir <app data> --env production`
//! 2. write a fresh 256-bit hex session token + "\n" to its stdin
//! 3. wait for `{"event":"ready","port":N}` on stdout
//! 4. keep stdin open; closing it (normal exit or crash of this process) makes
//!    the backend shut itself down, so it can never be orphaned.

use std::sync::Mutex;
use std::time::Duration;

use serde::Serialize;
use tauri::{AppHandle, Manager, State};
use tauri_plugin_shell::process::{CommandChild, CommandEvent};
use tauri_plugin_shell::ShellExt;

const STARTUP_TIMEOUT: Duration = Duration::from_secs(45);

#[derive(Clone, Serialize, Debug, PartialEq, Eq)]
#[serde(tag = "state", rename_all = "lowercase")]
pub enum BackendStatus {
    Starting,
    Ready { port: u16, token: String },
    Failed { reason: String },
}

pub struct Backend {
    status: Mutex<BackendStatus>,
    child: Mutex<Option<CommandChild>>,
}

impl Default for Backend {
    fn default() -> Self {
        Self { status: Mutex::new(BackendStatus::Starting), child: Mutex::new(None) }
    }
}

impl Backend {
    fn set(&self, s: BackendStatus) {
        *self.status.lock().expect("status lock") = s;
    }

    fn fail_if_starting(&self, reason: &str) {
        let mut st = self.status.lock().expect("status lock");
        if *st == BackendStatus::Starting {
            *st = BackendStatus::Failed { reason: reason.to_string() };
        }
    }

    pub fn shutdown(&self) {
        if let Some(child) = self.child.lock().expect("child lock").take() {
            // Dropping stdin would also stop it; kill is the hard guarantee.
            let _ = child.kill();
        }
    }
}

pub fn generate_token() -> Result<String, getrandom::Error> {
    let mut bytes = [0u8; 32];
    getrandom::fill(&mut bytes)?;
    Ok(bytes.iter().map(|b| format!("{b:02x}")).collect())
}

/// Parses the sidecar's ready line. Kept separate for unit testing.
pub fn parse_ready_line(line: &str) -> Option<u16> {
    let v: serde_json::Value = serde_json::from_str(line.trim()).ok()?;
    if v.get("event")?.as_str()? != "ready" {
        return None;
    }
    let port = v.get("port")?.as_u64()?;
    u16::try_from(port).ok().filter(|p| *p > 0)
}

pub fn start(app: &AppHandle) {
    let backend = app.state::<Backend>();
    let fail = |reason: String| backend.set(BackendStatus::Failed { reason });

    let data_dir = match app.path().app_data_dir() {
        Ok(d) => d,
        Err(e) => return fail(format!("app data dir unavailable: {e}")),
    };
    if let Err(e) = std::fs::create_dir_all(&data_dir) {
        return fail(format!("cannot create data dir: {e}"));
    }
    let token = match generate_token() {
        Ok(t) => t,
        Err(e) => return fail(format!("rng failure: {e}")),
    };

    let cmd = match app.shell().sidecar("webyuz-backend") {
        Ok(c) => c,
        Err(e) => return fail(format!("sidecar missing: {e}")),
    };
    let cmd = cmd.args(["--data-dir", &data_dir.to_string_lossy(), "--env", "production"]);
    let (mut rx, mut child) = match cmd.spawn() {
        Ok(pair) => pair,
        Err(e) => return fail(format!("sidecar spawn failed: {e}")),
    };
    if let Err(e) = child.write(format!("{token}\n").as_bytes()) {
        let _ = child.kill();
        return fail(format!("could not hand over session token: {e}"));
    }
    *backend.child.lock().expect("child lock") = Some(child);

    let handle = app.clone();
    tauri::async_runtime::spawn(async move {
        let backend = handle.state::<Backend>();
        let mut buf = String::new();
        while let Some(event) = rx.recv().await {
            match event {
                CommandEvent::Stdout(bytes) => {
                    buf.push_str(&String::from_utf8_lossy(&bytes));
                    while let Some(idx) = buf.find('\n') {
                        let line: String = buf.drain(..=idx).collect();
                        if let Some(port) = parse_ready_line(&line) {
                            backend.set(BackendStatus::Ready { port, token: token.clone() });
                            log::info!("backend ready on 127.0.0.1:{port}");
                        }
                    }
                }
                CommandEvent::Terminated(payload) => {
                    log::warn!("backend terminated: code={:?}", payload.code);
                    backend.set(BackendStatus::Failed {
                        reason: format!("backend exited (code {:?})", payload.code),
                    });
                    backend.child.lock().expect("child lock").take();
                    break;
                }
                CommandEvent::Error(e) => log::error!("backend process error: {e}"),
                _ => {}
            }
        }
    });

    let handle = app.clone();
    tauri::async_runtime::spawn(async move {
        tokio_sleep(STARTUP_TIMEOUT).await;
        let backend = handle.state::<Backend>();
        let timed_out = *backend.status.lock().expect("status lock") == BackendStatus::Starting;
        if timed_out {
            backend.fail_if_starting("backend did not become ready in time");
            backend.shutdown();
        }
    });
}

async fn tokio_sleep(d: Duration) {
    // tauri re-exports an async runtime; a blocking sleep on a worker thread is fine here.
    let _ = tauri::async_runtime::spawn_blocking(move || std::thread::sleep(d)).await;
}

#[tauri::command]
pub fn backend_status(backend: State<'_, Backend>) -> BackendStatus {
    backend.status.lock().expect("status lock").clone()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn token_is_64_hex_chars_and_unique() {
        let a = generate_token().unwrap();
        let b = generate_token().unwrap();
        assert_eq!(a.len(), 64);
        assert!(a.chars().all(|c| c.is_ascii_hexdigit()));
        assert_ne!(a, b);
    }

    #[test]
    fn parses_ready_line() {
        assert_eq!(parse_ready_line(r#"{"event":"ready","port":51234,"version":"0.1.0"}"#), Some(51234));
        assert_eq!(parse_ready_line("{\"event\":\"ready\",\"port\":0}"), None);
        assert_eq!(parse_ready_line("{\"event\":\"log\",\"port\":5}"), None);
        assert_eq!(parse_ready_line("{\"event\":\"ready\",\"port\":70000}"), None);
        assert_eq!(parse_ready_line("garbage"), None);
    }

    #[test]
    fn status_serialises_for_the_frontend() {
        let s = serde_json::to_string(&BackendStatus::Ready { port: 1, token: "t".into() }).unwrap();
        assert_eq!(s, r#"{"state":"ready","port":1,"token":"t"}"#);
        let f = serde_json::to_string(&BackendStatus::Failed { reason: "x".into() }).unwrap();
        assert_eq!(f, r#"{"state":"failed","reason":"x"}"#);
    }
}
