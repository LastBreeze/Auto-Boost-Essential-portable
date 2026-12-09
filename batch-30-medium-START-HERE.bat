@echo off
set "FAST_PARAMS=--crf 30 --enable-dlf 2 --luminance-qp-bias 10"
set "FINAL_PARAMS=--crf 30 --enable-dlf 2 --luminance-qp-bias 10 --film-grain -1"
set "FAST_SPEED=faster"
set "FINAL_SPEED=slow"
:: To change quality, edit --crf in both FAST_PARAMS and FINAL_PARAMS so they stay matching.
:: You can edit this file with Notepad++.
:: FAST_PARAMS and FINAL_PARAMS must be matching with the exception of photon/film-grain:
:: Only use --photon-noise or --film-grain in FINAL_PARAMS, adding it to FAST_PARAMS will break metrics.
:: FAST_SPEED and FINAL_SPEED take either a named speed or a preset number [-1-13]:
::   slower=2  slow=4  medium=5  fast=6  faster=8. Presets without a name, such as 1,
::   are written as the number itself. Set the speed here, never --preset in the params.

setlocal enableextensions disabledelayedexpansion
cd /d "%~dp0"
del tools\bat*.txt
move *.mkv videos-input
move *.mp4 videos-input
move *.m2ts videos-input
cls

:: Create marker
echo. > "tools\bat-used-%~nx0.txt"

:: Call dispatch.py with parameters
"VapourSynth\python.exe" "tools\dispatch.py" --final-speed %FINAL_SPEED% --fast-speed %FAST_SPEED% --fast-params "%FAST_PARAMS%" --final-params "%FINAL_PARAMS%"

echo All tasks finished.
pause
