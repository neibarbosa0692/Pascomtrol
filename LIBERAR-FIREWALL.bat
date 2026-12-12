@echo off
net session >nul 2>&1
if %errorlevel% neq 0 (
 echo Clique com o botao direito e escolha Executar como administrador.
 pause
 exit /b 1
)
netsh advfirewall firewall delete rule name="Pascomtrol TCP 8787" >nul 2>&1
netsh advfirewall firewall add rule name="Pascomtrol TCP 8787" dir=in action=allow protocol=TCP localport=8787 profile=private
if %errorlevel% equ 0 (echo Regra de firewall criada.) else (echo Nao foi possivel criar a regra.)
pause
