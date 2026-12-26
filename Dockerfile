FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt TikTokLive
COPY backend backend
COPY frontend frontend
COPY studio studio
CMD ["sh", "-c", "uvicorn --factory backend.app.main:create_app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
