fn main() {
    let manifest = tauri_build::AppManifest::new().commands(&["client_operation"]);
    tauri_build::try_build(tauri_build::Attributes::new().app_manifest(manifest))
        .expect("generate PCGA application metadata");
}
