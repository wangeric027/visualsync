#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]
use serde::{Deserialize, Serialize};
use std::{
    io::{BufRead, BufReader, Write},
    process::{Child, Command, Stdio},
    sync::{mpsc, Mutex},
    time::Duration,
};
use tauri::Manager;
use tauri_plugin_dialog::DialogExt;

#[derive(Clone, Serialize)]
struct Connection {
    url: String,
    token: String,
}
struct Service {
    connection: Connection,
    child: Mutex<Option<Child>>,
}
impl Service {
    fn stop(&self) {
        if let Some(mut child) = self.child.lock().unwrap().take() {
            #[cfg(unix)]
            unsafe {
                libc::kill(-(child.id() as i32), libc::SIGTERM);
            }
            let _ = child.kill();
            let _ = child.wait();
        }
    }
}
impl Drop for Service {
    fn drop(&mut self) {
        self.stop();
    }
}
#[derive(Deserialize)]
struct Ready {
    port: u16,
}

fn start_service(app: &tauri::App) -> Result<Service, Box<dyn std::error::Error>> {
    let workspace = app.path().app_data_dir()?;
    std::fs::create_dir_all(&workspace)?;
    let mut command;
    if cfg!(debug_assertions) {
        let python = std::env::var_os("VISUALSYNC_PYTHON")
            .map(std::path::PathBuf::from)
            .unwrap_or_else(|| {
                std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../../../.venv/bin/python")
            });
        command = Command::new(python);
        command.args(["-m", "visualsync.sidecar"]);
    } else {
        command = Command::new(
            app.path()
                .resource_dir()?
                .join("runtime/visualsync-sidecar"),
        );
    }
    #[cfg(unix)]
    {
        use std::os::unix::process::CommandExt;
        command.process_group(0);
    }
    let log = std::fs::File::create(workspace.join("sidecar.log"))?;
    let mut child = command
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(log)
        .spawn()?;
    let token = format!(
        "{}{}",
        uuid::Uuid::new_v4().simple(),
        uuid::Uuid::new_v4().simple()
    );
    let config = serde_json::json!({"token":token,"workspace":workspace,"development":cfg!(debug_assertions)});
    if let Err(error) = writeln!(child.stdin.as_mut().unwrap(), "{}", config) {
        let _ = child.kill();
        let _ = child.wait();
        return Err(error.into());
    }
    let stdout = child.stdout.take().unwrap();
    let (sender, receiver) = mpsc::channel();
    std::thread::spawn(move || {
        let mut reader = BufReader::new(stdout);
        let mut line = String::new();
        let result = reader.read_line(&mut line).map(|_| line);
        let _ = sender.send(result);
    });
    let ready = receiver
        .recv_timeout(Duration::from_secs(45))
        .map_err(|_| "Local service did not start within 45 seconds")
        .and_then(|r| r.map_err(|_| "Could not read local service startup"))
        .and_then(|line| {
            serde_json::from_str::<Ready>(&line)
                .map_err(|_| "Local service failed to start. See sidecar.log in application data.")
        });
    match ready {
        Ok(ready) if ready.port > 0 => Ok(Service {
            connection: Connection {
                url: format!("http://127.0.0.1:{}", ready.port),
                token,
            },
            child: Mutex::new(Some(child)),
        }),
        _ => {
            let _ = child.kill();
            let _ = child.wait();
            Err(
                "VisualSync local service could not start. See sidecar.log in application data."
                    .into(),
            )
        }
    }
}

#[tauri::command]
fn connection(service: tauri::State<Service>) -> Connection {
    service.connection.clone()
}
#[tauri::command]
async fn choose_folder(app: tauri::AppHandle) -> Result<Option<String>, String> {
    tauri::async_runtime::spawn_blocking(move || {
        app.dialog()
            .file()
            .blocking_pick_folder()
            .map(|p| {
                p.into_path()
                    .map(|p| p.to_string_lossy().into_owned())
                    .map_err(|e| e.to_string())
            })
            .transpose()
    })
    .await
    .map_err(|e| e.to_string())?
}
#[tauri::command]
async fn choose_export(app: tauri::AppHandle, name: String) -> Result<Option<String>, String> {
    tauri::async_runtime::spawn_blocking(move || {
        app.dialog()
            .file()
            .set_file_name(&name)
            .add_filter("Synchronized video", &["mov", "mkv"])
            .blocking_save_file()
            .map(|p| {
                p.into_path()
                    .map(|p| p.to_string_lossy().into_owned())
                    .map_err(|e| e.to_string())
            })
            .transpose()
    })
    .await
    .map_err(|e| e.to_string())?
}
fn main() {
    let app = tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .setup(|app| {
            let service = start_service(app)?;
            app.manage(service);
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![
            connection,
            choose_folder,
            choose_export
        ])
        .build(tauri::generate_context!())
        .expect("Could not initialize VisualSync");
    app.run(|handle, event| {
        if matches!(event, tauri::RunEvent::Exit) {
            handle.state::<Service>().stop();
        }
    });
}
