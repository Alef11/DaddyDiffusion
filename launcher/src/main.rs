//! DaddyDiffusion.exe
//!
//! A small launcher that carries the whole app (Python backend, ComfyUI engine,
//! built web UI and the `uv` package manager) as an embedded zip. On first run
//! it unpacks that into %LOCALAPPDATA%\DaddyDiffusion, lets `uv` install Python
//! 3.12 + PyTorch (CUDA) into a private virtualenv, and then starts the backend,
//! which opens the browser. Later starts skip straight to launching.

use anyhow::{bail, Context, Result};
use std::fs;
use std::io::{self, BufRead, Read, Write};
use std::net::TcpStream;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::time::{Duration, Instant};

static PAYLOAD: &[u8] = include_bytes!("../payload/payload.zip");
static PAYLOAD_ID: &str = include_str!("../payload/payload.id");

const MIN_DRIVER_MAJOR: u32 = 580; // CUDA 13.0 wheels

fn main() {
    #[cfg(windows)]
    win::setup_console();

    if let Err(e) = run() {
        eprintln!("\n  [ERROR] {e:#}\n");
        pause("Press Enter to close this window…");
        std::process::exit(1);
    }
}

fn run() -> Result<()> {
    banner();
    let home = home_dir()?;
    fs::create_dir_all(&home).with_context(|| format!("cannot create {}", home.display()))?;

    // Already running? Just bring the UI up.
    if let Some(url) = running_instance(&home) {
        println!("  DaddyDiffusion is already running - opening {url}");
        open_browser(&url);
        std::thread::sleep(Duration::from_secs(2));
        return Ok(());
    }
    #[cfg(windows)]
    let _guard = match win::single_instance() {
        Some(g) => g,
        None => {
            println!("  Another DaddyDiffusion window is starting up - waiting for it…");
            let deadline = Instant::now() + Duration::from_secs(600);
            while Instant::now() < deadline {
                if let Some(url) = running_instance(&home) {
                    open_browser(&url);
                    return Ok(());
                }
                std::thread::sleep(Duration::from_secs(1));
            }
            bail!("the other instance did not finish starting");
        }
    };

    let id = PAYLOAD_ID.trim();
    let app_dir = home.join("app").join(id);
    if !app_dir.join(".complete").exists() {
        println!("  Unpacking app files (version {id})…");
        extract(&home, &app_dir)?;
        cleanup_old_versions(&home, id);
    }

    check_gpu();

    let venv = home.join("venv");
    let synced_marker = venv.join(format!(".dd-synced-{id}"));
    let backend = app_dir.join("backend");
    if !synced_marker.exists() {
        println!();
        println!("  Installing Python runtime and PyTorch (CUDA).");
        println!("  First start downloads about 3-4 GB - this takes a few minutes.");
        println!("  Updates later only download what changed.\n");
        let uv = app_dir.join("uv.exe");
        let status = uv_command(&uv, &home)
            .args(["sync", "--frozen", "--no-dev", "--python", "3.12"])
            .current_dir(&backend)
            .status()
            .context("could not run the bundled uv.exe")?;
        if !status.success() {
            bail!(
                "installing the Python environment failed (exit {}).\n  Check your internet connection and start DaddyDiffusion again - it resumes where it stopped.",
                status.code().unwrap_or(-1)
            );
        }
        // remove markers of previous versions, then mark this one
        if let Ok(rd) = fs::read_dir(&venv) {
            for e in rd.flatten() {
                if e.file_name().to_string_lossy().starts_with(".dd-synced-") {
                    let _ = fs::remove_file(e.path());
                }
            }
        }
        fs::write(&synced_marker, b"ok")?;
        println!("\n  Environment ready.\n");
    }

    let python = venv.join("Scripts").join("python.exe");
    if !python.exists() {
        let _ = fs::remove_file(&synced_marker);
        bail!("Python environment is incomplete - restart DaddyDiffusion to repair it");
    }

    println!("  Starting DaddyDiffusion… your browser opens when it's ready.");
    println!("  Keep this window open while you use the app. Closing it stops everything.\n");

    let mut child = Command::new(&python)
        .args(["-m", "daddydiffusion"])
        .current_dir(&backend)
        .env("DD_HOME", &home)
        .env("PYTHONUNBUFFERED", "1")
        .env("PYTHONIOENCODING", "utf-8")
        .env("HF_HUB_DISABLE_TELEMETRY", "1")
        .env_remove("PYTHONPATH")
        .env_remove("PYTHONHOME")
        .stdin(Stdio::null())
        .spawn()
        .context("could not start the backend")?;

    #[cfg(windows)]
    win::kill_with_launcher(&child);

    let status = child.wait()?;
    if !status.success() {
        bail!(
            "DaddyDiffusion stopped unexpectedly (exit {}).\n  Logs: {}",
            status.code().unwrap_or(-1),
            home.join("data").join("logs").display()
        );
    }
    Ok(())
}

fn banner() {
    println!();
    println!("  ╔══════════════════════════════════════════╗");
    println!("  ║   DaddyDiffusion {:<24}║", env!("CARGO_PKG_VERSION"));
    println!("  ║   local AI image studio                  ║");
    println!("  ╚══════════════════════════════════════════╝");
    println!();
}

fn home_dir() -> Result<PathBuf> {
    if let Ok(p) = std::env::var("DD_HOME") {
        return Ok(PathBuf::from(p));
    }
    let base = std::env::var("LOCALAPPDATA").context("LOCALAPPDATA is not set")?;
    Ok(PathBuf::from(base).join("DaddyDiffusion"))
}

fn uv_command(uv: &Path, home: &Path) -> Command {
    let mut c = Command::new(uv);
    c.env("UV_PROJECT_ENVIRONMENT", home.join("venv"))
        .env("UV_CACHE_DIR", home.join("cache").join("uv"))
        .env("UV_PYTHON_INSTALL_DIR", home.join("python"))
        .env("UV_PYTHON_PREFERENCE", "only-managed")
        .env("UV_NO_CONFIG", "1")
        .env("UV_HTTP_TIMEOUT", "300")
        .env("UV_CONCURRENT_DOWNLOADS", "8")
        .env_remove("VIRTUAL_ENV")
        .env_remove("PYTHONPATH");
    c
}

fn extract(home: &Path, app_dir: &Path) -> Result<()> {
    let tmp = home.join("app").join(format!(".extract-{}", std::process::id()));
    let _ = fs::remove_dir_all(&tmp);
    fs::create_dir_all(&tmp)?;
    let mut zip = zip::ZipArchive::new(io::Cursor::new(PAYLOAD)).context("embedded payload is corrupt")?;
    let n = zip.len();
    for i in 0..n {
        let mut entry = zip.by_index(i)?;
        let Some(rel) = entry.enclosed_name() else { continue };
        let out = tmp.join(rel);
        if entry.is_dir() {
            fs::create_dir_all(&out)?;
            continue;
        }
        if let Some(parent) = out.parent() {
            fs::create_dir_all(parent)?;
        }
        let mut f = fs::File::create(&out).with_context(|| format!("cannot write {}", out.display()))?;
        io::copy(&mut entry, &mut f)?;
        if i % 200 == 0 || i + 1 == n {
            print!("\r  Unpacking… {:>3}%", (i + 1) * 100 / n);
            let _ = io::stdout().flush();
        }
    }
    println!();
    fs::write(tmp.join(".complete"), b"ok")?;
    let _ = fs::remove_dir_all(app_dir);
    fs::rename(&tmp, app_dir).context("could not move unpacked files into place")?;
    Ok(())
}

fn cleanup_old_versions(home: &Path, keep: &str) {
    if let Ok(rd) = fs::read_dir(home.join("app")) {
        for e in rd.flatten() {
            if e.file_name().to_string_lossy() != keep {
                let _ = fs::remove_dir_all(e.path());
            }
        }
    }
}

fn check_gpu() {
    let out = Command::new("nvidia-smi")
        .args(["--query-gpu=name,driver_version,memory.total", "--format=csv,noheader"])
        .stdout(Stdio::piped())
        .stderr(Stdio::null())
        .output();
    match out {
        Ok(o) if o.status.success() => {
            let text = String::from_utf8_lossy(&o.stdout);
            let line = text.lines().next().unwrap_or("").trim();
            println!("  GPU: {line}");
            let driver = line.split(',').nth(1).map(str::trim).unwrap_or("");
            let major: u32 = driver.split('.').next().and_then(|s| s.parse().ok()).unwrap_or(0);
            if major > 0 && major < MIN_DRIVER_MAJOR {
                println!();
                println!("  [WARNING] Your NVIDIA driver ({driver}) is too old for CUDA 13.");
                println!("            Please install driver {MIN_DRIVER_MAJOR} or newer from nvidia.com,");
                println!("            otherwise image generation will fail.");
                println!();
            }
        }
        _ => {
            println!("  [WARNING] No NVIDIA GPU / driver found (nvidia-smi not available).");
            println!("            DaddyDiffusion needs an NVIDIA GPU to generate images.\n");
        }
    }
}

/// Returns the URL of a running backend (from runtime.json) if it answers.
fn running_instance(home: &Path) -> Option<String> {
    let text = fs::read_to_string(home.join("runtime.json")).ok()?;
    let port: u16 = text.split("\"port\":").nth(1)?.trim_start().split(|c: char| !c.is_ascii_digit()).next()?.parse().ok()?;
    let addr = format!("127.0.0.1:{port}");
    let mut s = TcpStream::connect_timeout(&addr.parse().ok()?, Duration::from_millis(800)).ok()?;
    s.set_read_timeout(Some(Duration::from_secs(2))).ok()?;
    write!(s, "GET /api/health HTTP/1.0\r\nHost: 127.0.0.1\r\n\r\n").ok()?;
    let mut buf = String::new();
    let _ = s.take(4096).read_to_string(&mut buf);
    if buf.starts_with("HTTP/1.1 200") || buf.starts_with("HTTP/1.0 200") {
        Some(format!("http://127.0.0.1:{port}"))
    } else {
        None
    }
}

fn open_browser(url: &str) {
    let _ = Command::new("rundll32").args(["url.dll,FileProtocolHandler", url]).spawn();
}

fn pause(msg: &str) {
    println!("{msg}");
    let _ = io::stdin().lock().lines().next();
}

#[cfg(windows)]
mod win {
    use std::os::windows::io::AsRawHandle;
    use windows_sys::Win32::Foundation::{GetLastError, ERROR_ALREADY_EXISTS, HANDLE};
    use windows_sys::Win32::System::Console::{SetConsoleCtrlHandler, SetConsoleOutputCP, SetConsoleTitleW, CTRL_C_EVENT};
    use windows_sys::Win32::System::JobObjects::{
        AssignProcessToJobObject, CreateJobObjectW, JobObjectExtendedLimitInformation, SetInformationJobObject,
        JOBOBJECT_EXTENDED_LIMIT_INFORMATION, JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE,
    };
    use windows_sys::Win32::System::Threading::CreateMutexW;

    fn wide(s: &str) -> Vec<u16> {
        s.encode_utf16().chain(std::iter::once(0)).collect()
    }

    unsafe extern "system" fn on_ctrl(kind: u32) -> i32 {
        // Ctrl+C reaches the backend too, which shuts down cleanly; the launcher
        // just keeps waiting for it. Window close falls through to the default
        // handler, which ends us and (via the job object) the backend.
        (kind == CTRL_C_EVENT) as i32
    }

    pub fn setup_console() {
        unsafe {
            SetConsoleOutputCP(65001);
            SetConsoleTitleW(wide("DaddyDiffusion").as_ptr());
            SetConsoleCtrlHandler(Some(on_ctrl), 1);
        }
    }

    pub struct Guard(#[allow(dead_code)] HANDLE);

    pub fn single_instance() -> Option<Guard> {
        unsafe {
            let h = CreateMutexW(std::ptr::null(), 1, wide("Local\\DaddyDiffusionLauncher").as_ptr());
            if h.is_null() || GetLastError() == ERROR_ALREADY_EXISTS {
                None
            } else {
                Some(Guard(h))
            }
        }
    }

    /// Kill the backend (and through its own job, the engine) if the launcher dies.
    pub fn kill_with_launcher(child: &std::process::Child) {
        unsafe {
            let job = CreateJobObjectW(std::ptr::null(), std::ptr::null());
            if job.is_null() {
                return;
            }
            let mut info: JOBOBJECT_EXTENDED_LIMIT_INFORMATION = std::mem::zeroed();
            info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
            SetInformationJobObject(
                job,
                JobObjectExtendedLimitInformation,
                &info as *const _ as *const _,
                std::mem::size_of::<JOBOBJECT_EXTENDED_LIMIT_INFORMATION>() as u32,
            );
            AssignProcessToJobObject(job, child.as_raw_handle() as HANDLE);
            // The job handle is intentionally leaked: it closes when we exit.
        }
    }
}
