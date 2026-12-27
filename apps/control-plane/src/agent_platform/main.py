from fastapi import FastAPI

app = FastAPI(title="Agent Control Plane POC")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "control-plane"}
