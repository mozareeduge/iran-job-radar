#!/usr/bin/env sh
# Job Radar: guided start for macOS and Linux.
cd "$(dirname "$0")" || exit 1
command -v python3 >/dev/null 2>&1 || { echo "Python 3 is not installed: https://www.python.org/downloads/  |  پایتون ۳ نصب نیست"; exit 1; }
if [ ! -x .venv/bin/python ]; then
  echo "First time only: installing, takes 1-2 minutes. Please wait..."
  echo "فقط بار اول: در حال نصب، ۱ تا ۲ دقیقه طول می‌کشد. لطفاً صبر کنید..."
  if ! python3 -m venv .venv; then
    rm -rf .venv
    echo "Could not create the Python environment. On Debian/Ubuntu install it with: sudo apt install python3-venv"
    echo "محیط پایتون ساخته نشد. در دبیان/اوبونتو نصبش کنید: sudo apt install python3-venv"
    exit 1
  fi
  if ! .venv/bin/python -m pip install -q --disable-pip-version-check -r requirements.txt; then
    rm -rf .venv
    echo "Could not install the packages. Likely cause: no internet, or pip (pypi.org) is blocked on this network."
    echo "نصب نشد. علت محتمل: اینترنت وصل نیست یا pip (سایت pypi.org) روی این شبکه بسته است."
    echo "Fix the connection and run this again, or install by hand: / اتصال را درست کنید و دوباره اجرا کنید، یا دستی نصب کنید:"
    echo "  python3 -m venv .venv && .venv/bin/python -m pip install -r requirements.txt"
    exit 1
  fi
fi
exec .venv/bin/python -m jobradar start "$@"
