from fastapi import Depends, FastAPI, Header, HTTPException, status
from pydantic import BaseModel
from agent_platform.auth import Principal, assert_tool_allowed, resolve_principal
from agent_platform.guardrails import (
    compute_digest,
    guard_sql,
    mask_pii,
    scan_secrets,
    verify_anti_toctou,
)

app = FastAPI(title="Agent Control Plane POC")


class McpCallRequest(BaseModel):
    tool: str
    payload: dict = {}


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "control-plane"}


@app.post("/mcp/call")
def mcp_call(
    req: McpCallRequest,
    principal: Principal = Depends(resolve_principal),
    x_approval_digest: str | None = Header(default=None),
) -> dict:
    assert_tool_allowed(principal, req.tool)

    try:
        verify_anti_toctou(req.tool, req.payload, x_approval_digest)
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    try:
        scan_secrets(req.payload)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc

    if req.tool == "bi_query":
        sql = str(req.payload.get("sql", ""))
        try:
            enforced_sql = guard_sql(sql)
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc

        mock_rows = [{"id": 1, "email": "alice@example.com", "revenue": 1200}]
        return {
            "decision": "ALLOW",
            "tool": "bi_query",
            "sql_executed": enforced_sql,
            "rows": mask_pii(mock_rows),
            "digest": compute_digest(req.tool, req.payload),
        }

    branch = str(req.payload.get("branch", ""))
    if branch in {"main", "master"}:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="DIRECT_MAIN_FORBIDDEN")

    return {
        "decision": "ALLOW",
        "tool": "git_pr",
        "branch": branch or "feat/poc-fix",
        "digest": compute_digest(req.tool, req.payload),
    }
