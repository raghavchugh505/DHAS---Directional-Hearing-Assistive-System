@echo off
cd /d "%~dp0"

echo Starting SHAS server and public tunnel...
echo.

start "SHAS App (keep open)" cmd /k python app.py

timeout /t 6 /nobreak >nul

start "SHAS PUBLIC LINK (keep open)" cmd /k cloudflared tunnel --url http://127.0.0.1:8000 --no-autoupdate

echo.
echo ============================================================
echo  Two windows just opened. Keep BOTH open.
echo.
echo  Your public https link appears in the window titled
echo  "SHAS PUBLIC LINK" - inside a box, ending in
echo  .trycloudflare.com
echo.
echo  The link is NEW every time you run this.
echo  Closing either window kills the link.
echo ============================================================
echo.
pause
