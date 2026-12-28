FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8080

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY __init__.py agent.py ./helpdesk/
COPY tools/ ./helpdesk/tools/

CMD ["sh", "-c", "exec adk web --host 0.0.0.0 --port ${PORT:-8080} --allow_origins http://localhost:9090 --allow_origins http://127.0.0.1:9090 /app"]
