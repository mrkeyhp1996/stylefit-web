Set WshShell = CreateObject("WScript.Shell")
WshShell.CurrentDirectory = "C:\Stylefit Vibe Code\stylefit-web"
WshShell.Run "cmd /c ""C:\Stylefit Vibe Code\stylefit-web\run_server.bat""", 0, False
