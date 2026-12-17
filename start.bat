@echo off
setlocal
echo ============================================
echo   TaskPilot AI - Starting Development Servers
echo ============================================
echo.

where python >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python was not found in PATH.
    pause
    exit /b 1
)
where npm >nul 2>&1
if errorlevel 1 (
    echo [ERROR] npm was not found in PATH. Install Node.js first.
    pause
    exit /b 1
)

:: Start Backend
echo [1/2] Starting Backend (FastAPI on port 8000)...
start "TaskPilot Backend" /D "%~dp0backend" cmd /k "python -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000"

:: Wait for backend to become ready (max ~30s)
echo Waiting for backend health check at http://localhost:8000/health ...
set /a retries=0
:wait_backend
curl.exe -s -f -o nul http://localhost:8000/health >nul 2>&1
if not errorlevel 1 goto backend_ready
set /a retries+=1
if %retries% GEQ 30 goto backend_timeout
timeout /t 1 /nobreak >nul
goto wait_backend

:backend_ready
echo Backend is ready.
goto start_frontend

:backend_timeout
echo.
echo [WARNING] Backend did not respond on http://localhost:8000/health within 30 seconds.
echo           Check the "TaskPilot Backend" window for errors.
echo.
set "backend_failed=1"

:start_frontend
:: Start Frontend
echo [2/2] Starting Frontend (Vite on port 5173)...
start "TaskPilot Frontend" /D "%~dp0frontend" cmd /k "npm run dev"

echo.
echo ============================================
if defined backend_failed echo   Frontend started, but backend is NOT ready.
if not defined backend_failed echo   Both servers started!
echo   Backend:  http://localhost:8000
echo   Frontend: http://localhost:5173
echo ============================================
echo.
pause
if defined backend_failed exit /b 1
exit /b 0
