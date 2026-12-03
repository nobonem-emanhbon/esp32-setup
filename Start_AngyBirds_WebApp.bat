@echo off
title Angy Birds — ESP32 Stream Deck Studio
cd /d "C:\Users\Admin\Desktop\AngyBirds-Deck\webapp"
echo Starting Angy Birds Studio at http://127.0.0.1:5050 ...
start "" "http://127.0.0.1:5050"
python server.py
pause
