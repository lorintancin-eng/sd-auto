@echo off
setlocal EnableExtensions
chcp 65001 >nul

cd /d "%~dp0"

set "ACCOUNT_FILE=%~dp0flora_login_accounts_pending.txt"
set "USED_FILE=%~dp0flora_login_accounts_used.txt"
set "CHROME_PATH=C:\Program Files\Google\Chrome\Application\chrome.exe"
set "PYTHONIOENCODING=utf-8"

echo ============================================================
echo Flora automatic Microsoft login test
echo Working directory: %CD%
echo Account file: %ACCOUNT_FILE%
echo Used file: %USED_FILE%
if exist "%CHROME_PATH%" (
    echo Chrome: %CHROME_PATH%
) else (
    echo Chrome: auto-detect
)
echo Browser mode: incognito, isolated temporary profile
echo Screenshots: disabled
echo ============================================================
echo.

if not exist "%ACCOUNT_FILE%" (
    echo [ERROR] Account file was not found:
    echo %ACCOUNT_FILE%
    echo.
    pause
    exit /b 1
)

where python >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Python was not found in PATH.
    echo Please install Python or run this from the existing Python environment.
    echo.
    pause
    exit /b 1
)

if exist "%CHROME_PATH%" (
    python flora_login_automation.py ^
      --account-file "%ACCOUNT_FILE%" ^
      --used-file "%USED_FILE%" ^
      --count 5 ^
      --microsoft-login ^
      --timeout 120 ^
      --no-screenshots ^
      --incognito ^
      --chromium-path "%CHROME_PATH%"
) else (
    python flora_login_automation.py ^
      --account-file "%ACCOUNT_FILE%" ^
      --used-file "%USED_FILE%" ^
      --count 5 ^
      --microsoft-login ^
      --timeout 120 ^
      --no-screenshots ^
      --incognito
)

set "EXIT_CODE=%ERRORLEVEL%"
echo.
if "%EXIT_CODE%"=="0" (
    echo [OK] Flora login test finished with at least one successful account.
) else (
    echo [ERROR] Flora login test did not complete any account successfully. Exit code: %EXIT_CODE%
)
echo.
pause
exit /b %EXIT_CODE%
