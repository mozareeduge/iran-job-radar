@echo off
chcp 65001 >nul
cd /d "%~dp0"
where python >nul 2>nul || (echo Python is not installed. Install it from https://www.python.org/downloads/ and tick "Add python to PATH". & echo پایتون نصب نیست. از python.org نصب کنید و گزینهٔ Add python to PATH را بزنید. & pause & exit /b 1)
if exist .venv\Scripts\python.exe goto run
echo First time only: installing, takes 1-2 minutes. Please wait...
echo فقط بار اول: در حال نصب، ۱ تا ۲ دقیقه طول می‌کشد. لطفاً صبر کنید...
python -m venv .venv
if errorlevel 1 goto venvfail
.venv\Scripts\python.exe -m pip install -q --disable-pip-version-check -r requirements.txt
if errorlevel 1 goto pipfail
:run
set PYTHONIOENCODING=utf-8
.venv\Scripts\python.exe -m jobradar start %*
pause
exit /b

:venvfail
echo Could not create the Python environment. Reinstall Python from python.org and try again.
echo محیط پایتون ساخته نشد. پایتون را دوباره از python.org نصب کنید و دوباره امتحان کنید.
if exist .venv rmdir /s /q .venv
pause
exit /b 1

:pipfail
echo Could not install the packages. Likely cause: no internet, or pip / pypi.org is blocked on this network.
echo نصب نشد. علت محتمل: اینترنت وصل نیست یا pip / سایت pypi.org روی این شبکه بسته است.
echo Fix the connection and run this again, or install by hand:
echo اتصال را درست کنید و دوباره اجرا کنید، یا دستی نصب کنید:
echo   python -m venv .venv
echo   .venv\Scripts\python.exe -m pip install -r requirements.txt
if exist .venv rmdir /s /q .venv
pause
exit /b 1
