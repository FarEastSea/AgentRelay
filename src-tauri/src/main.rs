#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use serde::{Deserialize, Serialize};
use std::io::{BufRead, BufReader};
use std::path::PathBuf;
use std::process::{Child, ChildStdin, Command, Stdio};
use std::sync::{Arc, Mutex};
use tauri::menu::{Menu, MenuItem};
use tauri::tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent};
use tauri::{Manager, WindowEvent};

#[cfg(target_os = "windows")]
use std::os::windows::process::CommandExt;

#[cfg(target_os = "windows")]
const CREATE_NO_WINDOW: u32 = 0x0800_0000;

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
#[serde(default)]
struct SessionInfo {
    ready: bool,
    url: String,
    token: String,
    error: String,
}

struct BackendHandle {
    child: Option<Child>,
    stdin: Option<ChildStdin>,
    session: SessionInfo,
    data_dir: PathBuf,
    quitting: bool,
}

impl BackendHandle {
    fn shutdown(&mut self) {
        self.quitting = true;
        // Drop stdin first so sidecar shuts down gracefully.
        self.stdin.take();
        if let Some(mut child) = self.child.take() {
            let _ = child.kill();
            let _ = child.wait();
        }
    }
}

type SharedState = Arc<Mutex<BackendHandle>>;

#[tauri::command]
fn get_session(state: tauri::State<SharedState>) -> SessionInfo {
    state.lock().map(|g| g.session.clone()).unwrap_or_default()
}

#[tauri::command]
fn launch_installer_and_quit(
    app: tauri::AppHandle,
    state: tauri::State<SharedState>,
    path: String,
) -> Result<(), String> {
    let data_dir = state
        .lock()
        .map(|g| g.data_dir.clone())
        .map_err(|_| "状态锁异常".to_string())?;
    let updates_dir = data_dir
        .join("updates")
        .canonicalize()
        .map_err(|_| "更新目录不存在".to_string())?;
    let target = PathBuf::from(&path)
        .canonicalize()
        .map_err(|_| "安装器路径无效".to_string())?;
    let name = target
        .file_name()
        .and_then(|n| n.to_str())
        .unwrap_or_default();
    if target.parent() != Some(updates_dir.as_path())
        || !name.starts_with("AgentRelaySetup-update-")
        || !name.ends_with(".exe")
    {
        return Err("仅允许启动已校验的更新安装器".to_string());
    }
    if let Ok(mut g) = state.lock() {
        g.shutdown();
    }
    Command::new(&target)
        .spawn()
        .map_err(|e| format!("启动安装器失败: {}", e))?;
    app.exit(0);
    Ok(())
}

fn find_sidecar_binary() -> Option<PathBuf> {
    let exe_dir = std::env::current_exe().ok()?.parent()?.to_path_buf();
    let names = [
        "agentrelay-backend.exe",
        "agentrelay-backend-x86_64-pc-windows-msvc.exe",
        "agentrelay-backend",
    ];
    for name in names {
        let p = exe_dir.join(name);
        if p.is_file() {
            return Some(p);
        }
    }
    None
}

fn default_data_dir() -> PathBuf {
    if let Ok(profile) = std::env::var("USERPROFILE") {
        return PathBuf::from(profile).join(".agentrelay-office");
    }
    if let Ok(home) = std::env::var("HOME") {
        return PathBuf::from(home).join(".agentrelay-office");
    }
    PathBuf::from(".agentrelay-office")
}

fn spawn_backend(data_dir: &PathBuf) -> Result<(Child, ChildStdin, SessionInfo), String> {
    let sidecar = find_sidecar_binary()
        .ok_or_else(|| "未找到内置后端服务文件 agentrelay-backend".to_string())?;
    let mut cmd = Command::new(sidecar);
    cmd.arg("sidecar")
        .arg("--data")
        .arg(data_dir)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::null());
    #[cfg(target_os = "windows")]
    cmd.creation_flags(CREATE_NO_WINDOW);

    let mut child = cmd.spawn().map_err(|e| format!("启动后台服务失败: {}", e))?;
    let stdin = child.stdin.take().ok_or_else(|| "无法连接后台服务 stdin".to_string())?;
    let stdout = child.stdout.take().ok_or_else(|| "无法连接后台服务 stdout".to_string())?;

    let mut reader = BufReader::new(stdout);
    let mut line = String::new();
    let bytes = reader.read_line(&mut line).map_err(|e| format!("读取后台状态失败: {}", e))?;
    if bytes == 0 {
        let _ = child.kill();
        return Err("后台服务在启动阶段退出".to_string());
    }
    let session: SessionInfo = serde_json::from_str(line.trim())
        .map_err(|e| format!("后台状态解析失败: {}", e))?;
    if !session.ready || session.url.is_empty() {
        let _ = child.kill();
        return Err("后台服务未就绪".to_string());
    }
    Ok((child, stdin, session))
}

fn reveal_main_window(app: &tauri::AppHandle) {
    if let Some(win) = app.get_webview_window("main") {
        let _ = win.show();
        let _ = win.unminimize();
        let _ = win.set_focus();
    }
}

fn open_folder(path: &PathBuf) {
    let _ = std::fs::create_dir_all(path);
    #[cfg(target_os = "windows")]
    {
        let _ = Command::new("explorer").arg(path).spawn();
    }
    #[cfg(target_os = "macos")]
    {
        let _ = Command::new("open").arg(path).spawn();
    }
    #[cfg(all(unix, not(target_os = "macos")))]
    {
        let _ = Command::new("xdg-open").arg(path).spawn();
    }
}

fn main() {
    let data_dir = default_data_dir();
    let handle = Arc::new(Mutex::new(BackendHandle {
        child: None,
        stdin: None,
        session: SessionInfo::default(),
        data_dir: data_dir.clone(),
        quitting: false,
    }));

    match spawn_backend(&data_dir) {
        Ok((child, stdin, session)) => {
            if let Ok(mut g) = handle.lock() {
                g.child = Some(child);
                g.stdin = Some(stdin);
                g.session = session;
            }
        }
        Err(err) => {
            if let Ok(mut g) = handle.lock() {
                g.session = SessionInfo {
                    ready: false,
                    error: err,
                    ..Default::default()
                };
            }
        }
    }

    let exit_handle = handle.clone();
    let app = tauri::Builder::default()
        .manage(handle.clone())
        .plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| {
            reveal_main_window(app);
        }))
        .invoke_handler(tauri::generate_handler![get_session, launch_installer_and_quit])
        .setup(|app| {
            let show_item = MenuItem::with_id(app, "show", "打开工作室", true, None::<&str>)?;
            let data_item = MenuItem::with_id(app, "data", "打开数据目录", true, None::<&str>)?;
            let quit_item = MenuItem::with_id(app, "quit", "退出 AgentRelay", true, None::<&str>)?;
            let menu = Menu::with_items(app, &[&show_item, &data_item, &quit_item])?;

            let mut builder = TrayIconBuilder::new()
                .menu(&menu)
                .tooltip("AgentRelay Office")
                .show_menu_on_left_click(false)
                .on_tray_icon_event(|tray, event| {
                    if let TrayIconEvent::Click {
                        button: MouseButton::Left,
                        button_state: MouseButtonState::Up,
                        ..
                    } = event
                    {
                        reveal_main_window(tray.app_handle());
                    }
                })
                .on_menu_event(|app, event| match event.id().as_ref() {
                    "show" => reveal_main_window(app),
                    "data" => {
                        let st = app.state::<SharedState>();
                        let dir = st.lock().map(|g| g.data_dir.clone()).ok();
                        if let Some(d) = dir {
                            open_folder(&d);
                        }
                    }
                    "quit" => {
                        let st = app.state::<SharedState>();
                        if let Ok(mut g) = st.lock() {
                            g.shutdown();
                        }
                        app.exit(0);
                    }
                    _ => {}
                });

            if let Some(icon) = app.default_window_icon() {
                builder = builder.icon(icon.clone());
            }
            builder.build(app)?;
            Ok(())
        })
        .on_window_event(|window, event| {
            if let WindowEvent::CloseRequested { api, .. } = event {
                let st = window.app_handle().state::<SharedState>();
                let quitting = st.lock().map(|g| g.quitting).unwrap_or(false);
                if !quitting {
                    api.prevent_close();
                    let _ = window.hide();
                }
            }
        })
        .build(tauri::generate_context!())
        .expect("Failed to initialize AgentRelay desktop shell");

    app.run(move |_app, event| {
        if matches!(event, tauri::RunEvent::Exit | tauri::RunEvent::ExitRequested { .. }) {
            if let Ok(mut g) = exit_handle.lock() {
                if matches!(event, tauri::RunEvent::Exit) {
                    g.shutdown();
                }
            }
        }
    });
}
