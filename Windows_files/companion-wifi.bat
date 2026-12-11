@echo off
rem [PXLABS] Companion Wi-Fi: switch a companion WFB adapter between WFB and a 2.4 GHz Wi-Fi uplink.
rem Needs Windows Python 3.11 with PyQt5 (same as WFB Tool / Tracker Station). Copy to the desktop if wanted.
start "" pyw -3.11 "\\wsl.localhost\Ubuntu-24.04\home\pxlabs\wfb\WSL_Ground_Station_Pxlabs\tools\companion_wifi\companion_wifi_app.py"
