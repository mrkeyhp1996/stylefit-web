@echo off
cd /d "C:\Stylefit Vibe Code\stylefit-web"
set "PATH=C:\Users\PC\AppData\Local\Programs\Python\Python312;C:\Users\PC\AppData\Local\Programs\Python\Python312\Scripts;C:\Users\PC\AppData\Local\Microsoft\WinGet\Packages\Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe\ffmpeg-9.0.2-full_build\bin;%PATH%"

:loop
echo [%date% %time%] Starting StyleFit Server... >> server_startup.log
"C:\Users\PC\AppData\Local\Programs\Python\Python312\python.exe" server.py >> server_startup.log 2>&1
echo [%date% %time%] Server process stopped with exit code %errorlevel%. Restarting in 2s... >> server_startup.log
ping 127.0.0.1 -n 3 >nul
goto loop
