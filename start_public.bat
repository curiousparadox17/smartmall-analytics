@echo off
setlocal EnableExtensions
title Smart Mall Monitoring - Public Launcher

cd /d "%~dp0"

echo ============================================================
echo   Smart Mall Crowd Monitoring - Public Launcher
echo ============================================================
echo.

:: 1. Verify Python is installed
where python >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python was not found in PATH.
    echo Install Python 3.10+ and check "Add Python to PATH".
    echo.
    pause
    exit /b 1
)

:: 2. Verify app.py exists in project folder
if not exist "%~dp0app.py" (
    echo [ERROR] app.py was not found in "%~dp0".
    echo.
    pause
    exit /b 1
)

:: 3. Locate cloudflared in PATH or local .tools folder
where cloudflared >nul 2>&1
if errorlevel 1 (
    if exist "%~dp0.tools\cloudflared.exe" (
        set "PATH=%~dp0.tools;%PATH%"
    ) else (
        echo [ERROR] cloudflared was not found in PATH or "%~dp0.tools\cloudflared.exe".
        echo Install Cloudflare Tunnel via: winget install --id Cloudflare.cloudflared
        echo.
        pause
        exit /b 1
    )
)

:: 4. Run embedded Python supervisor directly from this script (zero temp script files)
python -u -c "import sys; m='#__PY_'+'START__'; src=open(sys.argv[1], encoding='utf-8').read().split(m, 1)[1]; exec(compile(src, sys.argv[1], 'exec'))" "%~f0"
set "EXIT_CODE=%ERRORLEVEL%"

if not "%EXIT_CODE%"=="0" (
    echo.
    pause
)

exit /b %EXIT_CODE%

#__PY_START__
import ctypes
import ctypes.wintypes as wintypes
import os
import re
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

PROJECT_DIR = os.path.dirname(os.path.abspath(sys.argv[1]))
LOCAL_HOST = "127.0.0.1"
LOCAL_PORT = 5000
LOCAL_BASE = f"http://{LOCAL_HOST}:{LOCAL_PORT}"
LOCAL_DASHBOARD = f"{LOCAL_BASE}/dashboard"
RUN_ID = f"{os.getpid()}_{int(time.time())}"
FLASK_LOG_PATH = os.path.join(tempfile.gettempdir(), f"smartmall_flask_{RUN_ID}.log")
CF_LOG_PATH = os.path.join(tempfile.gettempdir(), f"smartmall_cf_{RUN_ID}.log")


def log(msg=""):
    print(msg, flush=True)


def is_port_open(host, port):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex((host, port)) == 0


def create_kill_on_close_job():
    try:
        k32 = ctypes.windll.kernel32
        job = k32.CreateJobObjectW(None, None)
        if not job:
            return None

        class JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
            _fields_ = [
                ("PerProcessUserTimeLimit", ctypes.c_int64),
                ("PerJobUserTimeLimit", ctypes.c_int64),
                ("LimitFlags", wintypes.DWORD),
                ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t),
                ("ActiveProcessLimit", wintypes.DWORD),
                ("Affinity", ctypes.c_size_t),
                ("PriorityClass", wintypes.DWORD),
                ("SchedulingClass", wintypes.DWORD),
            ]

        class IO_COUNTERS(ctypes.Structure):
            _fields_ = [
                ("ReadOperationCount", ctypes.c_uint64),
                ("WriteOperationCount", ctypes.c_uint64),
                ("OtherOperationCount", ctypes.c_uint64),
                ("ReadTransferCount", ctypes.c_uint64),
                ("WriteTransferCount", ctypes.c_uint64),
                ("OtherTransferCount", ctypes.c_uint64),
            ]

        class JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
            _fields_ = [
                ("BasicLimitInformation", JOBOBJECT_BASIC_LIMIT_INFORMATION),
                ("IoInfo", IO_COUNTERS),
                ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t),
                ("PeakJobMemoryUsed", ctypes.c_size_t),
            ]

        info = JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
        info.BasicLimitInformation.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        k32.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info))
        return job
    except Exception:
        return None


def assign_job(job, proc):
    if job and proc and getattr(proc, "_handle", None):
        try:
            ctypes.windll.kernel32.AssignProcessToJobObject(job, int(proc._handle))
        except Exception:
            pass


def tail_file(path, max_lines=25):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            lines = f.readlines()
            return "".join(lines[-max_lines:]).strip()
    except Exception:
        return ""


def stop_proc(proc):
    if proc is None:
        return
    if proc.poll() is None:
        try:
            proc.terminate()
            proc.wait(timeout=3)
        except Exception:
            try:
                subprocess.run(
                    ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            except Exception:
                pass


def check_http_dashboard(url, timeout=5.0):
    req = urllib.request.Request(url, headers={"User-Agent": "SmartMall-Launcher/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        body = resp.read(4096).decode("utf-8", errors="replace")
        return resp.status, body


def main():
    if is_port_open(LOCAL_HOST, LOCAL_PORT):
        log(f"[ERROR] Port {LOCAL_PORT} is already in use on {LOCAL_HOST}.")
        log("Another server is already listening on port 5000.")
        log("Stop that server first, then run start_public.bat again.")
        return 1

    job = create_kill_on_close_job()
    flask_proc = None
    cf_proc = None
    flask_log = None
    cf_log = None

    def handle_signal(signum, frame):
        raise KeyboardInterrupt()

    for sig in (signal.SIGINT, getattr(signal, "SIGBREAK", signal.SIGINT), signal.SIGTERM):
        try:
            signal.signal(sig, handle_signal)
        except Exception:
            pass

    try:
        log("[1/4] Starting Flask application (python app.py)...")
        env = os.environ.copy()
        env["PYTHONUNBUFFERED"] = "1"
        flask_log = open(FLASK_LOG_PATH, "w", encoding="utf-8", errors="replace")
        flask_proc = subprocess.Popen(
            ["python", "app.py"],
            cwd=PROJECT_DIR,
            env=env,
            stdout=flask_log,
            stderr=subprocess.STDOUT,
        )
        assign_job(job, flask_proc)

        log(f"[2/4] Verifying {LOCAL_DASHBOARD} responds...")
        local_ready = False
        local_err = ""
        deadline = time.time() + 35.0
        while time.time() < deadline:
            if flask_proc.poll() is not None:
                log(f"\n[ERROR] Flask server exited early (exit code {flask_proc.returncode}).")
                flask_log.flush()
                err_tail = tail_file(FLASK_LOG_PATH)
                if err_tail:
                    log("--- Flask Output ---\n" + err_tail)
                return 1
            try:
                status, _ = check_http_dashboard(LOCAL_DASHBOARD, timeout=2.0)
                if status == 200:
                    local_ready = True
                    break
            except Exception as exc:
                local_err = str(exc)
                time.sleep(0.5)

        if not local_ready:
            log(f"\n[ERROR] Local dashboard {LOCAL_DASHBOARD} did not respond: {local_err}")
            flask_log.flush()
            err_tail = tail_file(FLASK_LOG_PATH)
            if err_tail:
                log("--- Flask Output ---\n" + err_tail)
            return 1

        log(f"      Local dashboard verified (HTTP 200): {LOCAL_DASHBOARD}")
        log("[3/4] Starting Cloudflare Tunnel (cloudflared tunnel --url http://127.0.0.1:5000 --no-autoupdate)...")

        cf_log = open(CF_LOG_PATH, "w", encoding="utf-8", errors="replace")
        cf_proc = subprocess.Popen(
            ["cloudflared", "tunnel", "--url", LOCAL_BASE, "--no-autoupdate"],
            cwd=PROJECT_DIR,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )
        assign_job(job, cf_proc)

        ansi_re = re.compile(r"\x1b\[[0-9;]*m")
        url_re = re.compile(r"https://[a-zA-Z0-9-]+\.trycloudflare\.com")
        extracted_url = None
        url_event = threading.Event()
        conn_event = threading.Event()

        def read_cf_async():
            nonlocal extracted_url
            try:
                for raw_line in cf_proc.stdout:
                    clean_line = ansi_re.sub("", raw_line)
                    cf_log.write(clean_line)
                    cf_log.flush()
                    if extracted_url is None:
                        m = url_re.search(clean_line)
                        if m:
                            extracted_url = m.group(0)
                            url_event.set()
                    if "Registered tunnel connection" in clean_line:
                        conn_event.set()
            except Exception:
                pass

        reader = threading.Thread(target=read_cf_async, daemon=True)
        reader.start()

        cf_deadline = time.time() + 35.0
        while time.time() < cf_deadline:
            if url_event.wait(timeout=0.4):
                break
            if cf_proc.poll() is not None:
                log(f"\n[ERROR] cloudflared exited unexpectedly (exit code {cf_proc.returncode}).")
                err_tail = tail_file(CF_LOG_PATH)
                if err_tail:
                    log("--- cloudflared Output ---\n" + err_tail)
                return 1
            if flask_proc.poll() is not None:
                log(f"\n[ERROR] Flask server stopped unexpectedly (exit code {flask_proc.returncode}).")
                return 1

        if not extracted_url:
            log("\n[ERROR] Could not extract a trycloudflare.com URL from cloudflared output within 35 seconds.")
            err_tail = tail_file(CF_LOG_PATH)
            if err_tail:
                log("--- cloudflared Output ---\n" + err_tail)
            return 1

        public_dashboard = f"{extracted_url}/dashboard"
        log(f"      Tunnel URL captured: {extracted_url}")
        log(f"[4/4] Testing public route: {public_dashboard} ...")

        conn_event.wait(timeout=8.0)

        public_ok = False
        last_public_err = "No response"
        pub_deadline = time.time() + 35.0
        while time.time() < pub_deadline:
            if cf_proc.poll() is not None:
                log(f"\n[ERROR] cloudflared stopped while testing public URL (exit code {cf_proc.returncode}).")
                err_tail = tail_file(CF_LOG_PATH)
                if err_tail:
                    log("--- cloudflared Output ---\n" + err_tail)
                return 1
            try:
                status, body = check_http_dashboard(public_dashboard, timeout=6.0)
                if status == 200 and "SmartMall" in body:
                    public_ok = True
                    break
                last_public_err = f"Unexpected HTTP {status}"
            except urllib.error.HTTPError as he:
                last_public_err = f"HTTP {he.code}: {he.reason}"
            except Exception as exc:
                last_public_err = str(exc)
            time.sleep(1.5)

        if not public_ok:
            log(f"\n[ERROR] Public URL check failed for {public_dashboard}")
            log(f"Reason: {last_public_err}")
            err_tail = tail_file(CF_LOG_PATH)
            if err_tail:
                log("--- cloudflared Output ---\n" + err_tail)
            return 1

        log("")
        log("============================================================")
        log("  STATUS: WORKING (Public /dashboard returned HTTP 200)")
        log("============================================================")
        log(f"  LOCAL DASHBOARD:  {LOCAL_DASHBOARD}")
        log(f"  PUBLIC BASE URL:  {extracted_url}")
        log(f"  PUBLIC DASHBOARD: {public_dashboard}")
        log("============================================================")
        log("  Keep this window open throughout your presentation.")
        log("  Press Ctrl+C or close this window to stop both processes.")
        log("============================================================")

        while True:
            if flask_proc.poll() is not None:
                log(f"\n[ERROR] Flask server stopped unexpectedly (exit code {flask_proc.returncode}).")
                err_tail = tail_file(FLASK_LOG_PATH)
                if err_tail:
                    log("--- Flask Output ---\n" + err_tail)
                return 1
            if cf_proc.poll() is not None:
                log(f"\n[ERROR] Cloudflare Tunnel exited unexpectedly (exit code {cf_proc.returncode}).")
                err_tail = tail_file(CF_LOG_PATH)
                if err_tail:
                    log("--- cloudflared Output ---\n" + err_tail)
                return 1
            time.sleep(1.0)

    except KeyboardInterrupt:
        log("\nStopping Flask server and Cloudflare Tunnel...")
        return 0
    finally:
        stop_proc(cf_proc)
        stop_proc(flask_proc)
        for fh in (flask_log, cf_log):
            if fh:
                try:
                    fh.close()
                except Exception:
                    pass
        for path in (FLASK_LOG_PATH, CF_LOG_PATH):
            try:
                if os.path.exists(path):
                    os.remove(path)
            except Exception:
                pass
        if job:
            try:
                ctypes.windll.kernel32.CloseHandle(job)
            except Exception:
                pass
        log("Stopped Flask and cloudflared cleanly.")


sys.exit(main())
