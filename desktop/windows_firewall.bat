@echo off
REM Run ONCE as Administrator. Allows inbound TCP 8000 on *Private* networks only (not public Wi-Fi).
netsh advfirewall firewall add rule name="LocalShare" dir=in action=allow protocol=TCP localport=8000 profile=private
echo Done. If you use another port, edit the number above.
pause
