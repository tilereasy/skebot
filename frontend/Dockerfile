FROM alpine:3.20

RUN addgroup -S skebot && adduser -S -G skebot skebot
USER skebot

CMD ["sh", "-c", "echo 'Hello from skebot frontend placeholder'; while true; do sleep 3600; done"]
