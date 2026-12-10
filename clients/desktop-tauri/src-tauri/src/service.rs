use serde_json::{json, Value};
use std::{
    collections::HashMap,
    io::{BufRead, BufReader, Write},
    os::windows::process::CommandExt,
    path::Path,
    process::{ChildStdin, Command, Stdio},
    sync::{
        atomic::{AtomicU64, Ordering},
        mpsc, Arc, Mutex,
    },
};
use tauri::{AppHandle, Emitter};

type Reply = Result<Value, String>;
type Pending = Arc<Mutex<HashMap<u64, mpsc::Sender<Reply>>>>;

pub struct Service {
    input: Mutex<Option<ChildStdin>>,
    pending: Pending,
    next_id: AtomicU64,
}

impl Service {
    pub fn start(
        app: AppHandle,
        resources: &Path,
        data: &Path,
        legacy: &Path,
    ) -> std::io::Result<Self> {
        let mut child = Command::new(resources.join("node.exe"))
            .arg(resources.join("service.cjs"))
            .args([resources, data, legacy])
            .env_remove("NODE_OPTIONS")
            .env_remove("NODE_PATH")
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::null())
            .creation_flags(0x08000000) // CREATE_NO_WINDOW
            .spawn()?;
        let input = child.stdin.take();
        let output = child.stdout.take().expect("piped service output");
        let pending: Pending = Arc::default();
        let replies = pending.clone();
        std::thread::spawn(move || {
            for line in BufReader::new(output).lines().map_while(Result::ok) {
                let Ok(message) = serde_json::from_str::<Value>(&line) else {
                    continue;
                };
                if let Some(id) = message["id"].as_u64() {
                    if let Some(sender) = replies.lock().unwrap().remove(&id) {
                        let result = match message["error"].as_str() {
                            Some(error) => Err(error.to_owned()),
                            None => Ok(message["result"].clone()),
                        };
                        let _ = sender.send(result);
                    }
                } else if let (Some(label), Some(name)) =
                    (message["window"].as_str(), message["event"].as_str())
                {
                    let _ = app.emit_to(label, name, &message["payload"]);
                }
            }
            replies.lock().unwrap().clear();
            let _ = child.wait();
        });
        Ok(Self {
            input: Mutex::new(input),
            pending,
            next_id: AtomicU64::new(1),
        })
    }

    pub async fn call(&self, method: &str, args: Vec<Value>) -> Reply {
        let id = self.next_id.fetch_add(1, Ordering::Relaxed);
        let (sender, receiver) = mpsc::channel();
        self.pending.lock().unwrap().insert(id, sender);
        if let Err(error) = self.write(json!({ "id": id, "method": method, "args": args })) {
            self.pending.lock().unwrap().remove(&id);
            return Err(error);
        }
        tauri::async_runtime::spawn_blocking(move || {
            receiver
                .recv()
                .map_err(|_| "The PCGA service stopped.".to_owned())?
        })
        .await
        .map_err(|error| error.to_string())?
    }

    pub fn log(&self, level: &str, message: &str, details: Value) {
        let _ = self.write(json!({ "method": "portal-log", "args": [level, message, details] }));
    }

    pub fn shutdown(&self) {
        self.input.lock().unwrap().take();
    }

    fn write(&self, message: Value) -> Result<(), String> {
        let mut input = self.input.lock().unwrap();
        let pipe = input.as_mut().ok_or("The PCGA service stopped.")?;
        writeln!(pipe, "{message}").map_err(|error| format!("PCGA service unavailable: {error}"))
    }
}
