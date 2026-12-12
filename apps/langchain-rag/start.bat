@echo off
title LangChain RAG

echo ============================================
echo   LangChain RAG Knowledge Base Q&A System
echo ============================================
echo.

where conda >nul 2>&1
if %ERRORLEVEL% neq 0 (
    echo [ERROR] conda not found
    pause
    exit /b 1
)

echo [1/2] Starting Backend on port 8001 ...
start "RAG-Backend" cmd /k "cd /d "%~dp0backend" && conda run -n langchain-rag python run.py"

echo [2/2] Starting Frontend on port 5173 ...
start "RAG-Frontend" cmd /k "cd /d "%~dp0frontend" && npx vite --host"

echo.
echo Waiting for services to start (12s) ...
timeout /t 12 /nobreak >nul

echo Opening browser ...
start http://localhost:5173

echo.
echo Backend : http://localhost:8001
echo Frontend: http://localhost:5173
echo API Docs: http://localhost:8001/docs
echo Admin: admin / 123456
echo.
echo Press any key to close this window ...
pause >nul
