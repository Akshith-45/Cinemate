web: cd backend && ENABLE_EMBEDDED_WORKER=false gunicorn wsgi:application --bind 0.0.0.0:$PORT --workers 2 --threads 4 --timeout 60
worker: cd backend && python worker.py
