# Smart Mall Monitoring — One-Click Public Launcher

Use `start_public.bat` to start your local Smart Mall Crowd Monitoring Flask application and expose it publicly through a temporary Cloudflare Quick Tunnel (`trycloudflare.com`) with one click.

---

## What `start_public.bat` Does

1. Checks that `python`, `app.py`, and `cloudflared` are available and that port `5000` is free.
2. Starts your Flask server using `python app.py`.
3. Verifies `http://127.0.0.1:5000/dashboard` responds with HTTP `200` before launching the tunnel.
4. Starts `cloudflared tunnel --url http://127.0.0.1:5000 --no-autoupdate` and captures its live output asynchronously.
5. Extracts the freshly generated `https://<name>.trycloudflare.com` hostname.
6. Tests `https://<name>.trycloudflare.com/dashboard` over the public internet and **only** reports `STATUS: WORKING` once the public request returns HTTP `200`.
7. Prints the ready-to-use line:
   ```text
   PUBLIC DASHBOARD: https://<actual-hostname>.trycloudflare.com/dashboard
   ```
8. Keeps both processes running and terminates both `python app.py` and `cloudflared` cleanly when you close the window or press `Ctrl + C`.

---

## How to Run

1. Open File Explorer to:
   ```text
   C:\Users\OJAS TOKE\.gemini\antigravity\scratch\smart-mall-monitoring
   ```
2. Double-click **`start_public.bat`** (or run `.\start_public.bat` in Command Prompt / PowerShell).
3. Wait until you see:
   ```text
   STATUS: WORKING (Public /dashboard returned HTTP 200)
   PUBLIC DASHBOARD: https://<actual-hostname>.trycloudflare.com/dashboard
   ```
4. Copy and open or share that `PUBLIC DASHBOARD` URL.
5. Keep the launcher window open during your presentation. Press **`Ctrl + C`** or close (`X`) the window to stop both servers cleanly.

---

## Troubleshooting

- **"Port 5000 is already in use":** Stop any existing server running on port `5000`, then double-click `start_public.bat` again.
- **"Python was not found in PATH":** Install Python 3.10+ and check **Add Python to PATH**.
- **"cloudflared was not found":** Install via `winget install --id Cloudflare.cloudflared` or keep `cloudflared.exe` in `.tools\cloudflared.exe`.
- **Tunnel fails or public URL check fails:** `start_public.bat` displays the exact HTTP error or `cloudflared` log output instead of showing an unverified URL.
