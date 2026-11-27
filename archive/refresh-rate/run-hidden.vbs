' Launches auto-refresh.ps1 with no visible window (works even when Windows Terminal is the default terminal).
Set sh = CreateObject("WScript.Shell")
sh.Run "powershell.exe -NoProfile -ExecutionPolicy Bypass -File ""D:\Tools\desktop-tweaks\refresh-rate\auto-refresh.ps1""", 0, False

