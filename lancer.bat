@echo off
rem Lance OptiPC depuis ce dossier, avec le Python fourni par l'appli installee, sinon celui du PC.
set "PY=%LOCALAPPDATA%\Programs\OptiPC\python\pythonw.exe"
if not exist "%PY%" set "PY=pyw.exe"
start "" "%PY%" "%~dp0app\main.pyw"
