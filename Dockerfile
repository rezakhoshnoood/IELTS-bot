FROM python:3.11-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 MPLCONFIGDIR=/tmp/matplotlib
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && useradd --create-home --uid 10001 bot \
    && mkdir /app/data && chown bot:bot /app/data
COPY ielts_daily ./ielts_daily
USER bot
CMD ["python", "-m", "ielts_daily", "listen"]
