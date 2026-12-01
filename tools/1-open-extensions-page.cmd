@echo off
REM AnswerFloat - open Edge extensions page
set "EXT=%~dp0.."
echo.
echo   Extension folder (pick THIS folder - it contains manifest.json):
echo   %EXT%
echo.
echo   Steps:
echo     1. Turn on "Developer mode" (top right of the page)
echo     2. Click "Load unpacked"
echo     3. Paste the path above, press Enter, then "Select Folder"
echo     4. "AnswerFloat" appears in the list = success
echo.
echo   Do NOT pick the "src" or "icons" subfolder.
echo.
start "" msedge.exe "edge://extensions/"
pause
