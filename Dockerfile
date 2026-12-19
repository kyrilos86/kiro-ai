FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 KIRO_ENV=production
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY kiro ./kiro
COPY static ./static
COPY app.py .
RUN useradd -m kiro && chown -R kiro /app
USER kiro
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s CMD python -c "import urllib.request,os;urllib.request.urlopen('http://127.0.0.1:'+os.environ.get('PORT','8000')+'/healthz')"
# --proxy-headers so rate limiting sees the real client IP behind Render/Fly/Railway's proxy
CMD ["sh", "-c", "uvicorn kiro.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
