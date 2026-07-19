@echo off
REM Quick setup script for integration testing
REM Creates .env file with prompts for Groww credentials

echo.
echo ========================================
echo BTST-Snipper Integration Testing Setup
echo ========================================
echo.
echo This script will help you set up credentials for integration testing.
echo.

REM Check if .env already exists
if exist .env (
    echo Found existing .env file.
    set /p OVERWRITE="Do you want to overwrite it? (y/n): "
    if /i not "%OVERWRITE%"=="y" (
        echo Keeping existing .env file.
        goto skip_env
    )
)

echo.
echo Please provide your Groww API credentials:
echo (Get these from your Groww account dashboard at groww.in)
echo.

set /p API_KEY="Enter your Groww API Key: "
if "%API_KEY%"=="" (
    echo Error: API key cannot be empty
    exit /b 1
)

set /p API_SECRET="Enter your Groww API Secret: "
if "%API_SECRET%"=="" (
    echo Error: API secret cannot be empty
    exit /b 1
)

REM Create .env file
(
    echo GROWW_API_KEY=%API_KEY%
    echo GROWW_API_SECRET=%API_SECRET%
) > .env

echo.
echo ✓ .env file created successfully
echo.

:skip_env

REM Test connection
echo Testing Groww API connection...
python -c "from groww_connection import connect; client = connect(); print('✓ Successfully connected to Groww API'); print('✓ Ready to run integration tests')" 2>nul

if errorlevel 1 (
    echo.
    echo ✗ Connection test failed. Please verify:
    echo   1. .env file has correct credentials
    echo   2. API key is approved in Groww dashboard (daily approval required)
    echo   3. F&O segment is enabled on your account
    echo   4. You have internet connection
    exit /b 1
)

echo.
echo ========================================
echo Setup Complete!
echo ========================================
echo.
echo Next steps:
echo.
echo   Run integration tests:
echo   ^> pytest test_integration.py -v
echo.
echo   Run all tests (unit + integration):
echo   ^> pytest -v
echo.
echo   Test specific feature:
echo   ^> pytest test_integration.py::TestFetchOHLCVLive -v
echo.
echo   For more info, see INTEGRATION_TESTING.md
echo.

pause
