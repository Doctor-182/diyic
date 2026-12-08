' VRDub frontend shortcut (ASCII only on purpose: wscript reads .vbs as ANSI).
' The backend launcher no longer opens a browser; this shortcut only opens the
' already-running Next.js frontend, and never starts the backend or a page server.
Option Explicit
Dim sh, url
Set sh = CreateObject("WScript.Shell")
url = "http://127.0.0.1:3399/"
sh.Run url, 1, False
