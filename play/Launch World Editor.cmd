@echo off
setlocal
set "ROOT=%~dp0.."
python "%ROOT%\tools\editor_server.py" %*
