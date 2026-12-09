FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DATABASE_PATH=/data/sols_macro_stats.sqlite3

WORKDIR /app
COPY requirements.txt ./requirements.txt
RUN python -m pip install --no-cache-dir --upgrade pip && \
    python -m pip install --no-cache-dir -r requirements.txt

COPY bot ./bot
COPY core ./core
COPY database ./database
COPY config ./config
COPY .env.example ./.env.example

RUN mkdir -p /data
VOLUME ["/data"]
CMD ["python", "-m", "bot.main"]
