FROM python:3.11-slim
WORKDIR /app
ENV PYTHONPATH=/app/src PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY src /app/src
EXPOSE 20370
CMD ["python3", "-m", "warmhold", "--db", "/var/lib/warmhold/state.sqlite", "serve", "--host", "0.0.0.0", "--port", "20370"]
