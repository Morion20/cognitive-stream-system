@echo off
echo ========================================
echo   Dual-Agent System - Setup
echo ========================================
echo.

echo [1/3] Checking Python...
python --version
if errorlevel 1 (
    echo ERROR: Python not found! Please install Python 3.8+
    pause
    exit /b 1
)

echo.
echo [2/3] Installing dependencies...
pip install -r requirements.txt
if errorlevel 1 (
    echo ERROR: Failed to install dependencies
    pause
    exit /b 1
)

echo.
echo [3/3] Setup complete!
echo.
echo ========================================
echo   Ready to start!
echo ========================================
echo.
echo To run the system:
echo   python run.py
echo.
echo Then open: http://127.0.0.1:8000
echo.
pause
