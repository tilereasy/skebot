from fastapi import FastAPI


def create_app(service_name: str) -> FastAPI:
    app = FastAPI(title=service_name)

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok", "service": service_name}

    return app
