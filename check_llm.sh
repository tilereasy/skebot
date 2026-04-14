#!/bin/bash
# Проверка доступности Ollama из Docker контейнера

set -e

echo "=== Проверка доступности Ollama ==="
echo ""

# Проверка доступности с хоста
echo "1. Проверка Ollama на хосте..."
if curl -s http://127.0.0.1:11434/api/tags > /dev/null 2>&1; then
    echo "   ✓ Ollama доступна на 127.0.0.1:11434"
else
    echo "   ✗ Ollama НЕ доступна на 127.0.0.1:11434"
    exit 1
fi

# Проверка на каком интерфейсе слушает
echo ""
echo "2. Проверка на каком интерфейсе слушает Ollama..."
LISTEN_ADDR=$(ss -tlnp 2>/dev/null | grep 11434 | awk '{print $4}' || echo "unknown")
echo "   Ollama слушает на: $LISTEN_ADDR"

if echo "$LISTEN_ADDR" | grep -q "127.0.0.1"; then
    echo "   ⚠ Ollama слушает только на localhost"
    echo "   Для Docker нужен 0.0.0.0:11434"
    echo "   Запусти: OLLAMA_HOST=0.0.0.0:11434 ollama serve"
fi

# Проверка доступности из контейнера
echo ""
echo "3. Проверка доступности из Docker контейнера..."

# Получаем IP хоста в docker сети
GATEWAY_IP=$(docker network inspect bridge --format='{{(index .IPAM.Config 0).Gateway}}' 2>/dev/null || echo "")

if [ -n "$GATEWAY_IP" ]; then
    echo "   Gateway IP (хост изнутри контейнера): $GATEWAY_IP"

    # Тест через alpine контейнер
    if docker run --rm alpine/curl curl -s --max-time 5 "http://$GATEWAY_IP:11434/api/tags" > /dev/null 2>&1; then
        echo "   ✓ Ollama доступна из контейнера через $GATEWAY_IP:11434"
        echo ""
        echo "Рекомендация: обнови docker-compose.yml:"
        echo "  LLM_SERVER_URL=http://$GATEWAY_IP:11434"
    else
        echo "   ✗ Ollama НЕ доступна из контейнера через $GATEWAY_IP:11434"
        echo ""
        echo "Проблема: Ollama слушает только 127.0.0.1"
        echo "Решение: перезапусти Ollama с OLLAMA_HOST=0.0.0.0:11434"
    fi
else
    echo "   Не удалось определить Docker gateway"
fi

echo ""
echo "=== Проверка переменных окружения в docker-compose.yml ==="
grep -E "(LLM_SERVER_URL|OLLAMA_URL)" docker-compose.yml | head -5
