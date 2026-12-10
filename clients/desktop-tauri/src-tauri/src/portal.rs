use crate::service::Service;
use base64::{engine::general_purpose::STANDARD, Engine};
use serde::Deserialize;
use serde_json::json;
use sha2::{Digest, Sha256};
use std::sync::Arc;
use tauri::{
    webview::NewWindowResponse, AppHandle, Emitter, Manager, Url, WebviewUrl, WebviewWindowBuilder,
    WindowEvent,
};
use webview2_com::{
    take_pwstr, Microsoft::Web::WebView2::Win32::*, NavigationCompletedEventHandler,
    ServerCertificateErrorDetectedEventHandler, WebResourceRequestedEventHandler,
};
use windows_core::{w, Interface, HSTRING, PWSTR};

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct Settings {
    url: Url,
    mode: String,
    mode_hosts: Vec<String>,
    pin_hosts: Vec<String>,
    fingerprints: Vec<String>,
    proxy_url: String,
}

fn external_page(url: &Url) -> bool {
    matches!(url.scheme(), "http" | "https") && url.host_str() != Some("tauri.localhost")
}

pub fn open(app: &AppHandle, settings: Settings) -> Result<(), String> {
    if !external_page(&settings.url) {
        return Err("Invalid PCGA portal address.".into());
    }
    if let Some(portal) = app.get_webview_window("portal") {
        portal.set_focus().map_err(|error| error.to_string())?;
        return Ok(());
    }

    let local_data = app
        .path()
        .app_local_data_dir()
        .map_err(|error| error.to_string())?;
    let mut args = "--disable-features=msWebOOUI,msPdfOOUI --autoplay-policy=no-user-gesture-required --disk-cache-size=33554432".to_string();
    let profile = if settings.proxy_url.is_empty() {
        "portal"
    } else {
        args.push_str(" --proxy-pac-url=");
        args.push_str(&settings.proxy_url);
        "portal-netbird"
    };
    let popup_app = app.clone();
    let window = WebviewWindowBuilder::new(
        app,
        "portal",
        WebviewUrl::External("about:blank".parse().unwrap()),
    )
    .title("PCGA TV Client")
    .inner_size(1280., 720.)
    .min_inner_size(900., 560.)
    .visible(false)
    .data_directory(local_data.join(profile))
    .additional_browser_args(&args)
    .on_navigation(|url| url.as_str() == "about:blank" || external_page(url))
    .on_new_window(move |url, _| {
        if external_page(&url) {
            if let Some(portal) = popup_app.get_webview_window("portal") {
                let _ = portal.navigate(url);
            }
        }
        NewWindowResponse::Deny
    })
    .build()
    .map_err(|error| error.to_string())?;

    let close_app = app.clone();
    window.on_window_event(move |event| {
        if matches!(event, WindowEvent::Destroyed) {
            if let Some(main) = close_app.get_webview_window("main") {
                let _ = main.show();
                let _ = main.set_focus();
            }
        }
    });

    let app = app.clone();
    window
        .with_webview(move |platform| {
            let result = unsafe {
                platform
                    .controller()
                    .CoreWebView2()
                    .and_then(|core| attach_handlers(&core, &app, Arc::new(settings)))
            };
            if let Err(error) = result {
                connection_error(&app, format!("Could not initialize the portal: {error}"));
            }
        })
        .map_err(|error| error.to_string())
}

fn connection_error(app: &AppHandle, message: String) {
    app.state::<Service>().log("error", &message, json!(null));
    if let Some(main) = app.get_webview_window("main") {
        let _ = main.show();
        let _ = main.set_focus();
        let _ = main.emit("pcga:status", &message);
    }
    let app = app.clone();
    let dispatch = app.clone();
    let _ = dispatch.run_on_main_thread(move || {
        if let Some(portal) = app.get_webview_window("portal") {
            let _ = portal.destroy();
        }
    });
}

unsafe fn attach_handlers(
    core: &ICoreWebView2,
    app: &AppHandle,
    settings: Arc<Settings>,
) -> windows_core::Result<()> {
    let certificate_settings = settings.clone();
    let certificate_app = app.clone();
    let certificate_handler =
        ServerCertificateErrorDetectedEventHandler::create(Box::new(move |_, event| {
            let Some(event) = event else { return Ok(()) };
            let mut uri = PWSTR::null();
            event.RequestUri(&mut uri)?;
            let uri = take_pwstr(uri);
            let Some(host) = Url::parse(&uri)
                .ok()
                .and_then(|url| url.host_str().map(str::to_owned))
            else {
                return Ok(());
            };
            if !certificate_settings.pin_hosts.contains(&host) {
                return Ok(());
            }
            let mut pem = PWSTR::null();
            event.ServerCertificate()?.ToPemEncoding(&mut pem)?;
            let matches = fingerprint(&take_pwstr(pem))
                .is_some_and(|pin| certificate_settings.fingerprints.contains(&pin));
            event.SetAction(if matches {
                COREWEBVIEW2_SERVER_CERTIFICATE_ERROR_ACTION_ALWAYS_ALLOW
            } else {
                COREWEBVIEW2_SERVER_CERTIFICATE_ERROR_ACTION_CANCEL
            })?;
            certificate_app.state::<Service>().log(
                if matches { "info" } else { "warning" },
                if matches {
                    "Accepted pinned PCGA certificate"
                } else {
                    "Rejected PCGA certificate"
                },
                json!({ "host": host }),
            );
            Ok(())
        }));
    let mut token = 0;
    core.cast::<ICoreWebView2_14>()?
        .add_ServerCertificateErrorDetected(&certificate_handler, &mut token)?;

    let header_settings = settings.clone();
    let resource_handler = WebResourceRequestedEventHandler::create(Box::new(move |_, event| {
        let Some(event) = event else { return Ok(()) };
        let request = event.Request()?;
        let mut uri = PWSTR::null();
        request.Uri(&mut uri)?;
        let url = Url::parse(&take_pwstr(uri)).ok();
        if url.as_ref().and_then(Url::host_str).is_some_and(|host| {
            header_settings
                .mode_hosts
                .iter()
                .any(|allowed| allowed == host)
        }) {
            let headers = request.Headers()?;
            headers.SetHeader(w!("X-PCGA-UI-Mode"), &HSTRING::from(&header_settings.mode))?;
            headers.SetHeader(w!("X-PCGA-Client"), w!("thin-client"))?;
        }
        Ok(())
    }));
    core.AddWebResourceRequestedFilter(w!("http://*"), COREWEBVIEW2_WEB_RESOURCE_CONTEXT_ALL)?;
    core.AddWebResourceRequestedFilter(w!("https://*"), COREWEBVIEW2_WEB_RESOURCE_CONTEXT_ALL)?;
    core.add_WebResourceRequested(&resource_handler, &mut token)?;

    let load_app = app.clone();
    let load_handler = NavigationCompletedEventHandler::create(Box::new(move |sender, event| {
        let (Some(sender), Some(event)) = (sender, event) else {
            return Ok(());
        };
        let mut url = PWSTR::null();
        sender.Source(&mut url)?;
        let url = take_pwstr(url);
        let mut success = windows_core::BOOL::default();
        event.IsSuccess(&mut success)?;
        if url == "about:blank" && success.as_bool() {
            return Ok(());
        }
        if success.as_bool() {
            if let Some(portal) = load_app.get_webview_window("portal") {
                let _ = portal.show();
                let _ = portal.set_focus();
            }
            if let Some(main) = load_app.get_webview_window("main") {
                let _ = main.hide();
            }
            load_app.state::<Service>().log(
                "info",
                "Portal finished loading",
                json!({ "url": url }),
            );
        } else {
            let mut status = COREWEBVIEW2_WEB_ERROR_STATUS::default();
            event.WebErrorStatus(&mut status)?;
            if status != COREWEBVIEW2_WEB_ERROR_STATUS_OPERATION_CANCELED {
                connection_error(
                    &load_app,
                    format!("Could not load the portal (WebView2 error {}).", status.0),
                );
            }
        }
        Ok(())
    }));
    core.add_NavigationCompleted(&load_handler, &mut token)?;
    core.Navigate(&HSTRING::from(settings.url.as_str()))
}

fn fingerprint(pem: &str) -> Option<String> {
    let encoded = pem
        .lines()
        .map(str::trim)
        .filter(|line| !line.starts_with("-----"))
        .collect::<String>();
    let der = STANDARD.decode(encoded).ok()?;
    Some(format!("{:x}", Sha256::digest(der)))
}
