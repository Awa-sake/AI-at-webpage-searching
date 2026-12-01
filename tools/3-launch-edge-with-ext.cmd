@echo off
REM AnswerFloat - launch Edge with the extension preloaded (separate profile, for quick test)
set "EXT=%~dp0.."
set "PROF=%LOCALAPPDATA%\AnswerFloatProfile"
set "EDGE=C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
if not exist "%EDGE%" set "EDGE=C:\Program Files\Microsoft\Edge\Application\msedge.exe"

echo.
echo   Launches Edge with a dedicated profile that always loads the extension.
echo   Good for a quick test; that profile has none of your normal logins/bookmarks.
echo   To install into your daily browser, use 1-open-extensions-page.cmd instead.
echo.
echo   Profile: %PROF%
echo   Ext dir: %EXT%
echo.
start "" "%EDGE%" --user-data-dir="%PROF%" --load-extension="%EXT%" --disable-extensions-except="%EXT%" "https://www.bing.com"
timeout /t 3 >nul
