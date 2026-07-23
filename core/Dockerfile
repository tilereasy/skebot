FROM python:3.12-slim

ARG LUA_VERSION=5.5.0
ARG LUA_MAJOR=5.5
ARG LUACHECK_VERSION=1.2.0

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/src \
    LUA_PATH="/app/src/lua_library/snippets/?.lua;/app/src/lua_library/snippets/?/?.lua;;"

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        build-essential \
        ca-certificates \
        curl \
        libreadline-dev \
        liblua5.4-dev \
        lua5.4 \
        luarocks \
        unzip \
    && curl -fsSL "https://www.lua.org/ftp/lua-${LUA_VERSION}.tar.gz" -o /tmp/lua.tar.gz \
    && mkdir -p /tmp/lua-src \
    && tar -xzf /tmp/lua.tar.gz -C /tmp/lua-src --strip-components=1 \
    && make -C /tmp/lua-src linux \
    && make -C /tmp/lua-src INSTALL_TOP="/opt/lua-${LUA_MAJOR}" install \
    && ln -sf "/opt/lua-${LUA_MAJOR}/bin/lua" "/usr/local/bin/lua${LUA_MAJOR}" \
    && ln -sf "/opt/lua-${LUA_MAJOR}/bin/luac" "/usr/local/bin/luac${LUA_MAJOR}" \
    && luarocks --lua-version=5.4 install luacheck "${LUACHECK_VERSION}" \
    && luacheck --version \
    && rm -rf /tmp/lua.tar.gz /tmp/lua-src \
    && rm -rf /var/lib/apt/lists/*

RUN useradd --create-home --shell /bin/bash skebot

COPY src ./src
RUN mkdir -p /app/data && chown -R skebot:skebot /app

USER skebot

CMD ["uvicorn", "backend_orchestrator.main:app", "--host", "0.0.0.0", "--port", "8000"]
