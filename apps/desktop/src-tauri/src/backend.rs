//! Lifecycle of the Python sidecar.
//!
//! Protocol (see ARCHITECTURE.md §IPC):
//! 1. spawn `webyuz-backend --data-dir <app data> --env production`
//! 2. write a fresh 256-bit hex session token + "\n" to its stdin
//! 3. wait for `{"event":"ready","port":N}` on stdout
//! 4. keep stdin open; closing it (normal exit or crash of this process) makes
//!    the backend shut itself down, so it can never be orphaned.
//! 5. if the backend exits unexpectedly it is restarted with a new token, at
//!    most `MAX_RESTARTS` times within `RESTART_WINDOW` (1 s, 2 s, 4 s backoff).
//!    A `{"event":"fatal","code":...}` line (e.g. a rolled back migration) is
//!    terminal: restarting would fail the same way. The UI can ask for one more
//!    attempt with `restart_backend` once the state is `failed`.

use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::sync::Mutex;
use std::time::{Duration, Instant};

use serde::Serialize;
use tauri::{AppHandle, Manager, State};
use tauri_plugin_shell::process::{CommandChild, CommandEvent};
use tauri_plugin_shell::ShellExt;

const STARTUP_TIMEOUT: Duration = Duration::from_secs(45);
const MAX_RESTARTS: usize = 3;
const RESTART_WINDOW: Duration = Duration::from_secs(600);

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
    /// Incremented on every spawn; stale timers and event loops compare against it.
    generation: AtomicU64,
    stopping: AtomicBool,
    restarts: Mutex<Vec<Instant>>,
}

impl Default for Backend {
    fn default() -> Self {
        Self {
            status: Mutex::new(BackendStatus::Starting),
            child: Mutex::new(None),
            generation: AtomicU64::new(0),
            stopping: AtomicBool::new(false),
            restarts: Mutex::new(Vec::new()),
        }
    }
}

/// Decides whether an unexpected exit may be followed by a restart; records it if so.
/// Returns the backoff delay.
pub fn allow_restart(history: &mut Vec<Instant>, now: Instant) -> Option<Duration> {
    history.retain(|t| now.duration_since(*t) < RESTART_WINDOW);
    if history.len() >= MAX_RESTARTS {
        return None;
    }
    let delay = Duration::from_secs(1 << history.len());
    history.push(now);
    Some(delay)
}

impl Backend {
    fn set(&self, s: BackendStatus) {
        *self.status.lock().expect("status lock") = s;
    }

    fn fail_if_starting(&self, reason: &str) {
        let mut st = self.status.lock().expect("status lock");
        if *st == BackendStatus::Starting {
            *st = BackendStatus::Failed {
                reason: reason.to_string(),
            };
        }
    }

    pub fn shutdown(&self) {
        self.stopping.store(true, Ordering::SeqCst);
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

/// Parses a fatal startup line (`{"event":"fatal","code":"migration_failed"}`).
pub fn parse_fatal_line(line: &str) -> Option<String> {
    let v: serde_json::Value = serde_json::from_str(line.trim()).ok()?;
    if v.get("event")?.as_str()? != "fatal" {
        return None;
    }
    let code = v.get("code")?.as_str()?;
    let valid = !code.is_empty()
        && code.len() <= 40
        && code.chars().all(|c| c.is_ascii_lowercase() || c == '_');
    valid.then(|| code.to_string())
}

pub fn start(app: &AppHandle) {
    let backend = app.state::<Backend>();
    let gen = backend.generation.fetch_add(1, Ordering::SeqCst) + 1;
    backend.set(BackendStatus::Starting);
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
    let cmd = cmd.args([
        "--data-dir",
        &data_dir.to_string_lossy(),
        "--env",
        "production",
    ]);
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
        let mut fatal: Option<String> = None;
        while let Some(event) = rx.recv().await {
            match event {
                CommandEvent::Stdout(bytes) => {
                    buf.push_str(&String::from_utf8_lossy(&bytes));
                    while let Some(idx) = buf.find('\n') {
                        let line: String = buf.drain(..=idx).collect();
                        if let Some(port) = parse_ready_line(&line) {
                            backend.set(BackendStatus::Ready {
                                port,
                                token: token.clone(),
                            });
                            log::info!("backend ready on 127.0.0.1:{port}");
                        } else if let Some(code) = parse_fatal_line(&line) {
                            log::error!("backend fatal: {code}");
                            fatal = Some(code);
                        }
                    }
                }
                CommandEvent::Terminated(payload) => {
                    log::warn!("backend terminated: code={:?}", payload.code);
                    if backend.generation.load(Ordering::SeqCst) != gen {
                        break; // an older process; a newer one is already running
                    }
                    backend.child.lock().expect("child lock").take();
                    let already_failed = matches!(
                        *backend.status.lock().expect("status lock"),
                        BackendStatus::Failed { .. }
                    );
                    if backend.stopping.load(Ordering::SeqCst) || already_failed {
                        break;
                    }
                    if let Some(code) = fatal.take() {
                        backend.set(BackendStatus::Failed { reason: code });
                        break;
                    }
                    let delay = allow_restart(
                        &mut backend.restarts.lock().expect("restarts lock"),
                        Instant::now(),
                    );
                    match delay {
                        Some(d) => {
                            log::warn!("restarting backend in {d:?}");
                            backend.set(BackendStatus::Starting);
                            let h = handle.clone();
                            tauri::async_runtime::spawn(async move {
                                tokio_sleep(d).await;
                                let b = h.state::<Backend>();
                                if !b.stopping.load(Ordering::SeqCst)
                                    && b.generation.load(Ordering::SeqCst) == gen
                                {
                                    start(&h);
                                }
                            });
                        }
                        None => backend.set(BackendStatus::Failed {
                            reason: format!("backend exited repeatedly (code {:?})", payload.code),
                        }),
                    }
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
        if backend.generation.load(Ordering::SeqCst) != gen {
            return; // a later start owns the timer now
        }
        let timed_out = *backend.status.lock().expect("status lock") == BackendStatus::Starting;
        if timed_out {
            backend.fail_if_starting("backend did not become ready in time");
            // Kill this generation's child; its exit is not restarted (state is failed).
            if let Some(child) = backend.child.lock().expect("child lock").take() {
                let _ = child.kill();
            }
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

/// User-requested retry after a terminal failure. Does nothing in other states.
#[tauri::command]
pub fn restart_backend(app: AppHandle, backend: State<'_, Backend>) -> BackendStatus {
    let failed = matches!(
        *backend.status.lock().expect("status lock"),
        BackendStatus::Failed { .. }
    );
    if failed && !backend.stopping.load(Ordering::SeqCst) {
        backend.restarts.lock().expect("restarts lock").clear();
        if let Some(child) = backend.child.lock().expect("child lock").take() {
            let _ = child.kill();
        }
        start(&app);
    }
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
        assert_eq!(
            parse_ready_line(r#"{"event":"ready","port":51234,"version":"0.1.0"}"#),
            Some(51234)
        );
        assert_eq!(parse_ready_line("{\"event\":\"ready\",\"port\":0}"), None);
        assert_eq!(parse_ready_line("{\"event\":\"log\",\"port\":5}"), None);
        assert_eq!(
            parse_ready_line("{\"event\":\"ready\",\"port\":70000}"),
            None
        );
        assert_eq!(parse_ready_line("garbage"), None);
    }

    #[test]
    fn parses_fatal_line() {
        assert_eq!(
            parse_fatal_line(r#"{"event":"fatal","code":"migration_failed"}"#).as_deref(),
            Some("migration_failed")
        );
        assert_eq!(
            parse_fatal_line(r#"{"event":"fatal","code":"<script>"}"#),
            None
        );
        assert_eq!(parse_fatal_line(r#"{"event":"ready","port":1}"#), None);
        assert_eq!(parse_fatal_line("x"), None);
    }

    #[test]
    fn restarts_are_bounded_with_backoff() {
        let mut h = Vec::new();
        let t0 = Instant::now();
        assert_eq!(allow_restart(&mut h, t0), Some(Duration::from_secs(1)));
        assert_eq!(allow_restart(&mut h, t0), Some(Duration::from_secs(2)));
        assert_eq!(allow_restart(&mut h, t0), Some(Duration::from_secs(4)));
        assert_eq!(allow_restart(&mut h, t0), None);
        // After the window the budget is available again.
        assert_eq!(
            allow_restart(&mut h, t0 + RESTART_WINDOW + Duration::from_secs(1)),
            Some(Duration::from_secs(1))
        );
    }

    #[test]
    fn status_serialises_for_the_frontend() {
        let s = serde_json::to_string(&BackendStatus::Ready {
            port: 1,
            token: "t".into(),
        })
        .unwrap();
        assert_eq!(s, r#"{"state":"ready","port":1,"token":"t"}"#);
        let f = serde_json::to_string(&BackendStatus::Failed { reason: "x".into() }).unwrap();
        assert_eq!(f, r#"{"state":"failed","reason":"x"}"#);
    }
}
