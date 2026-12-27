from fastapi import FastAPI

app = FastAPI(title="MCP Gateway POC")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "mcp-gateway"}
