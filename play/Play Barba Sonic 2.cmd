@echo off
setlocal
set "ROOT=%~dp0.."
set "ROM=%~dp0sonic2-barba.gen"
if not exist "%ROM%" (
    python "%ROOT%\tools\build.py" || exit /b 1
)
set "STATES_SRC=%~dp0states"
set "STATES_DST=%LOCALAPPDATA%\blastem\sonic2-barba"
if exist "%STATES_SRC%" (
    if not exist "%STATES_DST%" mkdir "%STATES_DST%" >nul 2>nul
    for %%F in ("%STATES_SRC%\*.state") do (
        if not exist "%STATES_DST%\%%~nxF" copy /Y "%%~fF" "%STATES_DST%\%%~nxF" >nul
    )
    if not "%~1"=="" (
        if exist "%STATES_SRC%\%~1.state" (
            copy /Y "%STATES_SRC%\%~1.state" "%STATES_DST%\quicksave.state" >nul
        ) else if exist "%STATES_SRC%\slot_%~1.state" (
            copy /Y "%STATES_SRC%\slot_%~1.state" "%STATES_DST%\quicksave.state" >nul
        ) else (
            for %%F in ("%STATES_SRC%\*%~1*.state") do (
                copy /Y "%%~fF" "%STATES_DST%\quicksave.state" >nul
                goto :launched_qs
            )
        )
    )
)
:launched_qs
set "BLASTEM=%ROOT%\.tools\blastem\blastem-win64-1.0.0\blastem.exe"
if exist "%BLASTEM%" (
    start "" "%BLASTEM%" "%ROM%"
    exit /b 0
)
where blastem >nul 2>nul
if %ERRORLEVEL%==0 (
    start "" blastem "%ROM%"
    exit /b 0
)
echo BlastEm not found. Run powershell -File "%ROOT%\tools\bootstrap.ps1" to download it.
pause
