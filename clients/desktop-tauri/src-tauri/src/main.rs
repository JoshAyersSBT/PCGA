#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod portal;
mod service;

use serde_json::Value;
use service::Service;
use std::process::Command;
use tauri::{
    menu::{Menu, MenuItem, Submenu},
    webview::NewWindowResponse,
    AppHandle, Manager, RunEvent, WebviewUrl, WebviewWindow, WebviewWindowBuilder, WindowEvent,
};

fn local_window(
    app: &AppHandle,
    label: &str,
    page: &str,
    title: &str,
    size: (f64, f64),
    minimum: (f64, f64),
) -> tauri::Result<WebviewWindow> {
    let window = WebviewWindowBuilder::new(app, label, WebviewUrl::App(page.into()))
        .title(title)
        .inner_size(size.0, size.1)
        .min_inner_size(minimum.0, minimum.1)
        .on_navigation(move |url| {
            url.scheme() == "tauri"
                || matches!(
                    (url.scheme(), url.host_str()),
                    ("http" | "https", Some("tauri.localhost"))
                )
        })
        .on_new_window(|_, _| NewWindowResponse::Deny);
    window.build()
}

fn show_tool(app: &AppHandle, label: &str) -> tauri::Result<()> {
    if let Some(window) = app.get_webview_window(label) {
        window.show()?;
        return window.set_focus();
    }
    if label == "debug" {
        local_window(
            app,
            label,
            "debug.html",
            "PCGA Client Debug",
            (1120., 760.),
            (760., 500.),
        )?;
    } else {
        local_window(
            app,
            label,
            "optical.html",
            "Import optical disc",
            (680., 680.),
            (460., 520.),
        )?;
    }
    Ok(())
}

fn menu(app: &AppHandle) -> tauri::Result<Menu<tauri::Wry>> {
    let import = MenuItem::with_id(app, "optical", "Import optical disc…", true, Some("F8"))?;
    let media = Submenu::with_items(app, "Media", true, &[&import])?;
    let debug = MenuItem::with_id(app, "debug", "Debug console", true, Some("F12"))?;
    let devtools = MenuItem::with_id(
        app,
        "devtools",
        "WebView2 DevTools",
        true,
        Some("Ctrl+Shift+I"),
    )?;
    let tools = Submenu::with_items(app, "Tools", true, &[&debug, &devtools])?;
    Menu::with_items(app, &[&media, &tools])
}

fn devtools(app: &AppHandle) {
    if let Some(window) = app
        .get_webview_window("portal")
        .or_else(|| app.get_webview_window("main"))
    {
        window.open_devtools();
    }
}

#[tauri::command]
async fn client_operation(
    app: AppHandle,
    window: WebviewWindow,
    method: String,
    args: Vec<Value>,
) -> Result<Value, String> {
    // The application ACL also restricts this command to the local origin.
    let allowed = match window.label() {
        "main" => matches!(
            method.as_str(),
            "discover"
                | "get-paired"
                | "validate-paired"
                | "pair-server"
                | "forget-paired"
                | "remote-refresh"
                | "connect"
                | "debug-open"
        ),
        "debug" => matches!(
            method.as_str(),
            "debug-snapshot"
                | "debug-clear"
                | "debug-show-log"
                | "debug-devtools"
                | "debug-server-catalog"
                | "debug-server-log"
        ),
        "optical" => matches!(
            method.as_str(),
            "optical:drives"
                | "optical:state"
                | "optical:start"
                | "optical:cancel"
                | "optical:poll"
        ),
        _ => false,
    };
    if !allowed {
        return Err("This window cannot use the requested client operation.".into());
    }

    let service = app.state::<Service>();
    match method.as_str() {
        "connect" => {
            let settings = service.call("connect", args).await?;
            let settings = serde_json::from_value(settings).map_err(|error| error.to_string())?;
            portal::open(&app, settings)?;
            Ok(Value::Bool(true))
        }
        "debug-open" => {
            show_tool(&app, "debug").map_err(|error| error.to_string())?;
            Ok(Value::Bool(true))
        }
        "debug-devtools" => {
            devtools(&app);
            Ok(Value::Bool(true))
        }
        "debug-show-log" => {
            let file = service.call("debug-log-path", args).await?;
            let path = file.as_str().ok_or("Missing debug log path.")?;
            Command::new("explorer.exe")
                .arg(format!("/select,{path}"))
                .spawn()
                .map_err(|error| error.to_string())?;
            Ok(file)
        }
        _ => service.call(&method, args).await,
    }
}

fn main() {
    tauri::Builder::default()
        .invoke_handler(tauri::generate_handler![client_operation])
        .setup(|app| {
            let handle = app.handle();
            let resources = app.path().resource_dir()?;
            let data = app.path().app_data_dir()?;
            let legacy = app.path().data_dir()?.join("pcga-tv-client");
            app.manage(Service::start(handle.clone(), &resources, &data, &legacy)?);
            app.set_menu(menu(handle)?)?;
            let main = local_window(
                handle,
                "main",
                "index.html",
                "PCGA TV Client",
                (1280., 720.),
                (900., 560.),
            )?;
            let handle = handle.clone();
            main.on_window_event(move |event| {
                if matches!(event, WindowEvent::CloseRequested { .. }) {
                    handle.exit(0);
                }
            });
            Ok(())
        })
        .on_menu_event(|app, event| match event.id().as_ref() {
            "optical" | "debug" => {
                if let Err(error) = show_tool(app, event.id().as_ref()) {
                    app.state::<Service>()
                        .log("error", &error.to_string(), Value::Null);
                }
            }
            "devtools" => devtools(app),
            _ => {}
        })
        .build(tauri::generate_context!())
        .expect("initialize PCGA TV Client")
        .run(|app, event| {
            if matches!(event, RunEvent::Exit) {
                app.state::<Service>().shutdown();
            }
        });
}
