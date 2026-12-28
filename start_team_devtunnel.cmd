@echo off
rem Double-click to share the running CSR tool with your team on its permanent dev-tunnel link.
rem Keep this window open while the team uses the tool. Closing it stops the link.
title CSR tool - team link (close this window to stop sharing)

set "DT=%LOCALAPPDATA%\Microsoft\WinGet\Packages\Microsoft.devtunnel_Microsoft.Winget.Source_8wekyb3d8bbwe\devtunnel.exe"
if not exist "%DT%" set "DT=devtunnel"

powershell -NoProfile -Command "if (-not (Get-NetTCPConnection -State Listen -LocalPort 8501 -ErrorAction SilentlyContinue)) { exit 1 }"
if errorlevel 1 (
  echo The CSR tool is not running on port 8501. Start the app first, then run this file again.
  pause
  exit /b 1
)

rem Make sure you are signed in (opens a GitHub sign-in if needed).
"%DT%" user show | findstr /C:"Logged in" >nul || "%DT%" user login -g -d

rem Re-create the tunnel if it expired (dev tunnels expire after 30 days unused).
"%DT%" show narrator-csr >nul 2>&1
if errorlevel 1 (
  "%DT%" create narrator-csr --allow-anonymous -d "Narrator CSR tool"
  "%DT%" port create narrator-csr -p 8501 --protocol http
)

echo.
echo Share the "Connect via browser" link below with your team.
echo Keep this window open and the PC awake. Close the window to stop sharing.
echo.
"%DT%" host narrator-csr
pause
