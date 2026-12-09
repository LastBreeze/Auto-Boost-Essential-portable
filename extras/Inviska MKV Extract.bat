@echo off
cd /d "%~dp0..\tools\MKVToolNix"
:: Point Inviska at this portable copy of MKVToolNix, wherever the folder lives.
set "MKVTN=%CD:\=/%"
powershell -NoProfile -Command "$p='InviskaMKVExtract.ini'; $c=Get-Content $p; $c=$c -replace '^MKVToolNixPath=.*','MKVToolNixPath=%MKVTN%'; Set-Content $p $c"
start "" "InviskaMKVExtract.exe"
exit
