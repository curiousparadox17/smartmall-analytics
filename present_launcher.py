import ctypes
import ctypes.wintypes as wintypes
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import webbrowser

try:
    import winreg
except ImportError:
    winreg = None


PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))
LOCAL_HOST = "127.0.0.1"
LOCAL_PORT = 5000
LOCAL_BASE = f"http://{LOCAL_HOST}:{LOCAL_PORT}"
LOCAL_DASHBOARD = f"{LOCAL_BASE}/dashboard"
PUBLIC_LINK_FILE = os.path.join(PROJECT_DIR, "PUBLIC_LINK.txt")

RUN_ID = f"{os.getpid()}_{int(time.time())}"
FLASK_LOG_PATH = os.path.join(tempfile.gettempdir(), f"smartmall_present_flask_{RUN_ID}.log")
CF_LOG_PATH = os.path.join(tempfile.gettempdir(), f"smartmall_present_cf_{RUN_ID}.log")


def log(msg=""):
    print(msg, flush=True)


def is_port_open(host, port):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.6)
        return sock.connect_ex((host, port)) == 0


def check_http_dashboard(url, timeout=5.0):
    req = urllib.request.Request(url, headers={"User-Agent": "SmartMall-PresentLauncher/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        body = resp.read(8192).decode("utf-8", errors="replace")
        return resp.status, body


def find_cloudflared():
    local_bin = os.path.join(PROJECT_DIR, ".tools", "cloudflared.exe")
    if os.path.isfile(local_bin):
        return local_bin
    path_bin = shutil.which("cloudflared")
    if path_bin:
        return path_bin
    return None


def find_chrome():
    if winreg is not None:
        for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
            try:
                with winreg.OpenKey(
                    hive, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\chrome.exe"
                ) as key:
                    val, _ = winreg.QueryValueEx(key, "")
                    if val and os.path.isfile(val):
                        return val
            except OSError:
                pass

    candidates = [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        os.path.join(os.environ.get("LOCALAPPDATA", ""), r"Google\Chrome\Application\chrome.exe"),
    ]
    for path in candidates:
        if path and os.path.isfile(path):
            return path

    return shutil.which("chrome")


def open_in_chrome(url):
    chrome_exe = find_chrome()
    if chrome_exe:
        try:
            subprocess.Popen(
                [chrome_exe, url],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return True, chrome_exe
        except Exception as exc:
            log(f"[WARN] Could not launch Chrome directly ({exc}); using default browser.")
    try:
        webbrowser.open(url)
        return True, "default browser"
    except Exception as exc:
        return False, str(exc)


def create_kill_on_close_job():
    """Win32 Job Object so closing the launcher window stops child processes we started."""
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


def main():
    no_browser = "--no-browser" in sys.argv

    cf_exe = find_cloudflared()
    if not cf_exe:
        log("[ERROR] cloudflared.exe was not found in .tools\\cloudflared.exe or system PATH.")
        log("Troubleshooting:")
        log("  - Ensure .tools\\cloudflared.exe exists in the project folder, or")
        log("  - Install Cloudflare Tunnel via: winget install --id Cloudflare.cloudflared")
        return 1

    app_py = os.path.join(PROJECT_DIR, "app.py")
    if not os.path.isfile(app_py):
        log(f"[ERROR] app.py not found in {PROJECT_DIR}")
        return 1

    job = create_kill_on_close_job()
    flask_proc = None
    started_flask = False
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
        # 1. Check port 5000 before starting Flask
        if is_port_open(LOCAL_HOST, LOCAL_PORT):
            log(f"[1/4] Port {LOCAL_PORT} is already occupied. Checking if Smart Mall Monitoring is running...")
            try:
                status, body = check_http_dashboard(LOCAL_DASHBOARD, timeout=3.0)
                if status == 200 and "SmartMall" in body:
                    log(f"      Reusing existing Flask server at {LOCAL_DASHBOARD} (HTTP 200).")
                    started_flask = False
                else:
                    log(f"[ERROR] Port {LOCAL_PORT} is in use by a different service (HTTP {status}).")
                    log("Troubleshooting: Stop the application using port 5000 and run PRESENT_PROJECT.bat again.")
                    return 1
            except Exception as exc:
                log(f"[ERROR] Port {LOCAL_PORT} is occupied, but {LOCAL_DASHBOARD} did not respond cleanly: {exc}")
                log("Troubleshooting: Stop the process occupying port 5000 and run PRESENT_PROJECT.bat again.")
                return 1
        else:
            log("[1/4] Starting existing Flask application (python app.py)...")
            env = os.environ.copy()
            env["PYTHONUNBUFFERED"] = "1"
            flask_log = open(FLASK_LOG_PATH, "w", encoding="utf-8", errors="replace")
            flask_proc = subprocess.Popen(
                [sys.executable, "app.py"],
                cwd=PROJECT_DIR,
                env=env,
                stdout=flask_log,
                stderr=subprocess.STDOUT,
            )
            assign_job(job, flask_proc)
            started_flask = True

            log(f"[2/4] Waiting for {LOCAL_DASHBOARD} to respond...")
            local_ready = False
            local_err = ""
            deadline = time.time() + 35.0
            while time.time() < deadline:
                if flask_proc.poll() is not None:
                    log(f"\n[ERROR] Flask server exited unexpectedly (exit code {flask_proc.returncode}).")
                    flask_log.flush()
                    err_tail = tail_file(FLASK_LOG_PATH)
                    if err_tail:
                        log("--- Flask Output ---\n" + err_tail)
                    return 1
                try:
                    status, body = check_http_dashboard(LOCAL_DASHBOARD, timeout=2.0)
                    if status == 200 and "SmartMall" in body:
                        local_ready = True
                        break
                    local_err = f"Unexpected HTTP {status}"
                except Exception as exc:
                    local_err = str(exc)
                time.sleep(0.5)

            if not local_ready:
                log(f"\n[ERROR] Local dashboard {LOCAL_DASHBOARD} failed to respond: {local_err}")
                flask_log.flush()
                err_tail = tail_file(FLASK_LOG_PATH)
                if err_tail:
                    log("--- Flask Output ---\n" + err_tail)
                return 1

            log(f"      Local dashboard is ready (HTTP 200): {LOCAL_DASHBOARD}")

        # 2. Start Cloudflare Quick Tunnel
        step_label = "[2/3]" if not started_flask else "[3/4]"
        log(f"{step_label} Starting Cloudflare Quick Tunnel...")
        log(f"      Command: {cf_exe} tunnel --url {LOCAL_BASE} --no-autoupdate")

        cf_log = open(CF_LOG_PATH, "w", encoding="utf-8", errors="replace")
        cf_proc = subprocess.Popen(
            [cf_exe, "tunnel", "--url", LOCAL_BASE, "--no-autoupdate"],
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
                        match = url_re.search(clean_line)
                        if match:
                            extracted_url = match.group(0)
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
                log("Troubleshooting: Check internet connectivity and firewall permissions for cloudflared.exe.")
                return 1
            if started_flask and flask_proc.poll() is not None:
                log(f"\n[ERROR] Flask server stopped unexpectedly (exit code {flask_proc.returncode}).")
                return 1

        if not extracted_url:
            log("\n[ERROR] Could not extract a trycloudflare.com URL from cloudflared output within 35 seconds.")
            err_tail = tail_file(CF_LOG_PATH)
            if err_tail:
                log("--- cloudflared Output ---\n" + err_tail)
            return 1

        public_dashboard = f"{extracted_url}/dashboard"
        verify_label = "[3/3]" if not started_flask else "[4/4]"
        log(f"      Captured tunnel URL: {extracted_url}")
        log(f"{verify_label} Verifying public dashboard responds: {public_dashboard} ...")

        conn_event.wait(timeout=10.0)
        # Allow Cloudflare DNS record propagation before first Windows DNS lookup
        # to avoid poisoning Windows DNS Client negative NXDOMAIN cache.
        time.sleep(5.0)

        public_ok = False
        last_err = "No response"
        pub_deadline = time.time() + 45.0
        while time.time() < pub_deadline:
            if cf_proc.poll() is not None:
                log(f"\n[ERROR] cloudflared disconnected before public check succeeded (exit code {cf_proc.returncode}).")
                err_tail = tail_file(CF_LOG_PATH)
                if err_tail:
                    log("--- cloudflared Output ---\n" + err_tail)
                return 1
            try:
                status, body = check_http_dashboard(public_dashboard, timeout=6.0)
                if status == 200 and "SmartMall" in body:
                    public_ok = True
                    break
                last_err = f"Unexpected HTTP {status}"
            except urllib.error.HTTPError as he:
                last_err = f"HTTP {he.code}: {he.reason}"
            except Exception as exc:
                last_err = str(exc)
                if "getaddrinfo" in last_err:
                    subprocess.run(["ipconfig", "/flushdns"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            time.sleep(2.0)

        if not public_ok:
            log(f"\n[ERROR] Public dashboard verification failed for {public_dashboard}")
            log(f"Reason: {last_err}")
            err_tail = tail_file(CF_LOG_PATH)
            if err_tail:
                log("--- cloudflared Output ---\n" + err_tail)
            log("Troubleshooting: Ensure outbound HTTPS/QUIC traffic to trycloudflare.com is allowed.")
            return 1

        # Save verified link to PUBLIC_LINK.txt
        with open(PUBLIC_LINK_FILE, "w", encoding="utf-8") as f:
            f.write(public_dashboard + "\n")

        log("")
        log("====================================")
        log("SMART MALL MONITORING IS LIVE")
        log("====================================")
        log("PUBLIC DASHBOARD LINK:")
        log(public_dashboard)
        log("====================================")
        log(f"Saved link to: {PUBLIC_LINK_FILE}")
        log(f"Local server:  {LOCAL_DASHBOARD} ({'started by launcher' if started_flask else 'reused existing'})")

        if not no_browser:
            opened, target = open_in_chrome(public_dashboard)
            if opened:
                log(f"Opened dashboard in {target}.")
            else:
                log(f"[WARN] Could not auto-open browser ({target}). Copy the link above manually.")

        log("")
        log("Keep this window open throughout your presentation.")
        log("Press Ctrl+C or close this window to stop the launcher.")
        log("====================================")

        # Monitor running processes throughout presentation
        while True:
            if cf_proc.poll() is not None:
                log(f"\n[ERROR] Cloudflare Tunnel disconnected unexpectedly (exit code {cf_proc.returncode}).")
                err_tail = tail_file(CF_LOG_PATH)
                if err_tail:
                    log("--- cloudflared Output ---\n" + err_tail)
                log("Re-run PRESENT_PROJECT.bat to establish a fresh public tunnel.")
                return 1
            if started_flask and flask_proc.poll() is not None:
                log(f"\n[ERROR] Flask server stopped unexpectedly (exit code {flask_proc.returncode}).")
                err_tail = tail_file(FLASK_LOG_PATH)
                if err_tail:
                    log("--- Flask Output ---\n" + err_tail)
                return 1
            time.sleep(1.0)

    except KeyboardInterrupt:
        log("\nStopping launcher...")
        return 0
    finally:
        stop_proc(cf_proc)
        if started_flask:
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
        if started_flask:
            log("Stopped Flask and cloudflared started by this launcher.")
        else:
            log("Stopped cloudflared (left pre-existing Flask server running).")


if __name__ == "__main__":
    sys.exit(main())
