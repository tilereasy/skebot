FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/src

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        lua5.4 \
        luarocks \
        gcc \
        make \
        liblua5.4-dev \
    && luarocks install luacheck \
    && rm -rf /var/lib/apt/lists/*

RUN useradd --create-home --shell /bin/bash skebot

COPY src ./src
RUN mkdir -p /app/data && chown -R skebot:skebot /app

USER skebot

CMD ["uvicorn", "backend_orchestrator.main:app", "--host", "0.0.0.0", "--port", "8000"]
