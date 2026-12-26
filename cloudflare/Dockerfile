FROM python:3.13-slim
RUN pip install --no-cache-dir "telethon==1.46.0"
WORKDIR /app
COPY telegram_analiz telegram_analiz
COPY api api
COPY public public
COPY cloudflare/server.py cloudflare/server.py
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
USER nobody
EXPOSE 8080
CMD ["python", "cloudflare/server.py"]
