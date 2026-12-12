@echo off
chcp 65001 >nul
echo ============================================
echo   正在停止 LangChain RAG 服务...
echo ============================================
echo.

:: Kill backend (port 8001)
for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":8001" ^| findstr "LISTENING"') do (
    echo 停止后端 PID: %%a
    taskkill /PID %%a /F >nul 2>&1
)

:: Kill frontend (port 5173)
for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":5173" ^| findstr "LISTENING"') do (
    echo 停止前端 PID: %%a
    taskkill /PID %%a /F >nul 2>&1
)

echo.
echo 已停止所有服务。
timeout /t 2 /nobreak >nul
