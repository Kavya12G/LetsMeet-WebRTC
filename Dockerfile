FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# --proxy-headers: trust X-Forwarded-For from Railway's edge so rate limiting sees real client IPs.
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --ws websockets --timeout-keep-alive 75 --proxy-headers --forwarded-allow-ips='*'"]
