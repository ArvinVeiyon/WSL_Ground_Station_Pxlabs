@echo off
rem [PXLABS] WFB Tool: debug + configuration for the WSL WFB-NG ground station (system_wsl_gs.md 7.10).
rem Needs Windows Python 3.11 with PyQt5 (same as Tracker Station). Copy to the desktop if wanted.
start "" pyw -3.11 "\\wsl.localhost\Ubuntu-24.04\home\pxlabs\wfb\WSL_Ground_Station_Pxlabs\tools\wfb_tool\wfb_tool.py"
