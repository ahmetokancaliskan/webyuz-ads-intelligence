fn main() {
    // Restrict the IPC surface: only the commands listed here can be invoked
    // from the webview, and only if a capability grants them.
    tauri_build::try_build(tauri_build::Attributes::new().app_manifest(
        tauri_build::AppManifest::new().commands(&["backend_status", "restart_backend"]),
    ))
    .expect("failed to run tauri-build");
}
