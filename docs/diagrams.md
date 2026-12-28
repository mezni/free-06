# Diagrams — Agent Harness POC

This document contains the architectural flowcharts for the Agent Harness Proof of Concept.

## 1. Architecture Overview (flowchart TB)

```mermaid
flowchart TB
    subgraph Client "Client & Orchestration"
        VSC["VS Code
.vscode/mcp.json"]
        CI["GitHub Actions CI
ruff · pytest · docker build"]
    end

    subgraph Local "POC Local Stack (Docker Compose · ENVIRONMENT=local)"
        GW["mcp-gateway (:8080)
FastAPI · git_pr, bi_query"]

        subgraph CP "control-plane (:8000 · FastAPI)"
            AUTH["Auth & RBAC
Default Deny (401/403)"]
            GRD["Guardrails & Anti-TOCTOU
SQL LIMIT · PII · Digest (409)"]
            FAC["Adapter Factory
adapters.py / factory.py"]
            AUD["Audit Chain
SHA-256 append-only"]
        end

        GIT["git-bare
app-repo.git")]
        DB["db-bi
PostgreSQL 16 mock")]
        LOG["audit.jsonl
WORM volume")]
        CFG["config/
agents/*.yaml · runtime-rules.yaml"]
    end

    subgraph Runner "Isolated Runner"
        ISO["worker/isolated_pytest.py
--network=none · --read-only"]
    end

    subgraph Azure "Target Promotion (ENVIRONMENT=azure)"
        ENTRA["Microsoft Entra ID
OIDC / RBAC & ABAC"]
        KV["Azure Key Vault
Managed Identity"]
        ACA["Azure Container Apps
Internal TLS"]
        BLOB["Azure Blob Storage
Immutable WORM"]
    end

    VSC -->|"HTTP MCP + headers"| GW
    GW -->|"POST /mcp/call"| AUTH
    AUTH --> GRD
    GRD --> FAC
    CFG -.->|"mounted :ro"| CP

    GRD -->|"PR branch only"| GIT
    GRD -->|"SELECT + LIMIT + PII mask"| DB
    AUD -->|"O_APPEND + prev_hash"| LOG

    CI -->|"lint & tests"| ISO
    ISO -.->|"ephemeral test run"| VSC

    FAC -.->|"EntraIdAuthVerifier"| ENTRA
    FAC -.->|"KeyVaultSecretProvider"| KV
    FAC -.->|"AzureBlobWormSink"| BLOB
    Local -.->|"replaces compose on rollout"| ACA
    

## 2. External & Developer Layer (flowchart LR)

```mermaid
flowchart LR
    subgraph Ext "External & Developer Layer"
        VSC["VS Code Client
.vscode/mcp.json"]
        GHA["GitHub Actions CI
.github/workflows/ci.yml"]
    end

    subgraph GW_Pkg "apps/mcp-gateway"
        GW_SRV["server.py
FastAPI /mcp/tools · /mcp/call"]
        GW_CLI["client.py
httpx proxy"]
        GW_SRV --> GW_CLI
    end

    subgraph CP_Pkg "apps/control-plane (agent_platform)"
        CP_MAIN["main.py
FastAPI /health · /mcp/call"]
        CP_AUTH["auth.py
Principal · ROLE_TOOLS"]
        CP_GRD["guardrails.py
SQL · Secrets · PII · Anti-TOCTOU"]
        CP_AUD["audit.py
append_audit_event (SHA-256)"]
        CP_FAC["factory.py
build_adapters()"]
        CP_ADP["adapters.py
Auth · Secrets · WORM Protocols"]

        CP_MAIN --> CP_AUTH
        CP_MAIN --> CP_GRD
        CP_MAIN --> CP_AUD
        CP_MAIN --> CP_FAC
        CP_FAC --> CP_ADP
    end

    subgraph Config "config/ (mounted :ro)"
        AGENTS["agents/
agent-dev.yaml · agent-bi.yaml"]
        RULES["guardrails/
runtime-rules.yaml"]
    end

    subgraph Data "Local Persistence & Execution"
        GIT["git-bare
app-repo.git")]
        DB["db-bi
PostgreSQL 16)"]
        WORM["audit.jsonl
O_APPEND volume)"]
        ISO["worker/isolated_pytest.py
--network=none · --read-only"]
    end

    subgraph Azure "Azure Adapters (ENVIRONMENT=azure)"
        ENTRA["EntraIdAuthVerifier
Microsoft Entra ID"]
        KV["KeyVaultSecretProvider
Azure Key Vault"]
        BLOB["AzureBlobWormSink
Azure Blob WORM"]
    end

    VSC -->|"HTTP MCP"| GW_SRV
    GW_CLI -->|"POST /mcp/call"| CP_MAIN

    RULES -.-> CP_GRD
    AGENTS -.-> CP_AUTH

    CP_MAIN -->|"git_pr (no main)"| GIT
    CP_MAIN -->|"bi_query (SELECT + LIMIT)"| DB
    CP_AUD -->|"hash-chained JSONL"| WORM

    GHA -->|"pytest / lint"| ISO
    CP_ADP -.->|"azure"| ENTRA
    CP_ADP -.->|"azure"| KV
    CP_ADP -.->|"azure"| BLOB
```

## 3. Data Models & Protocols (classDiagram)

```mermaid
classDiagram
    %% === Request / Domain Models ===
    class ToolCallRequest {
        <<PydanticModel>>
        +str tool
        +dict payload
    }

    class McpCallRequest {
        <<PydanticModel>>
        +str tool
        +dict payload
    }

    class Principal {
        <<frozen_dataclass>>
        +str role
        +str tenant_id
    }

    class TokenClaims {
        <<frozen_dataclass>>
        +str subject
        +tuplestr roles
        +str tenant_id
    }

    %% === Protocols (Ports) ===
    class AuthVerifier {
        <<Interface>>
        +verify_bearer(token: str) TokenClaims
    }

    class SecretProvider {
        <<Interface>>
        +get_secret(name: str) str
    }

    class WormAuditSink {
        <<Interface>>
        +append_json_line(blob_name: str, line: str) None
    }

    %% === Local Adapters (ENVIRONMENT=local) ===
    class LocalEnvAuthVerifier {
        +verify_bearer(token: str) TokenClaims
    }

    class EnvSecretProvider {
        +get_secret(name: str) str
    }

    class LocalFileAuditSink {
        +str path
        +append_json_line(blob_name: str, line: str) None
    }

    %% === Azure Adapters (ENVIRONMENT=azure) ===
    class EntraIdAuthVerifier {
        +str tenant_id
        +str audience
        +verify_bearer(token: str) TokenClaims
    }

    class KeyVaultSecretProvider {
        +str vault_url
        +get_secret(name: str) str
    }

    class AzureBlobWormSink {
        +str account_url
        +str container
        +append_json_line(blob_name: str, line: str) None
    }

    %% === Core Services / Modules ===
    class AdapterFactory {
        <<module: factory>>
        +build_adapters() tupleAuthVerifier, SecretProvider, WormAuditSink
    }

    class AuthService {
        <<module: auth>>
        +dict ROLE_TOOLS
        +resolve_principal(x_agent_role, x_tenant_id) Principal
        +assert_tool_allowed(principal: Principal, tool: str) None
    }

    class Guardrails {
        <<module: guardrails>>
        +load_rules() dict
        +compute_digest(tool: str, payload: dict) str
        +verify_anti_toctou(tool: str, payload: dict, provided_digest: str) None
        +scan_secrets(value: Any) None
        +guard_sql(query: str, max_limit: int, default_limit: int) str
        +mask_pii(rows: listdict) listdict
    }

    class AuditLogger {
        <<module: audit>>
        +Path DEFAULT_AUDIT_PATH
        +append_audit_event(role, tenant_id, tool, decision, reason, digest, trace_id, extra) dict
        -_last_hash(path: Path) str
    }

    %% === Relationships ===
    AuthVerifier <|.. LocalEnvAuthVerifier : implements
    AuthVerifier <|.. EntraIdAuthVerifier : implements
    SecretProvider <|.. EnvSecretProvider : implements
    SecretProvider <|.. KeyVaultSecretProvider : implements
    WormAuditSink <|.. LocalFileAuditSink : implements
    WormAuditSink <|.. AzureBlobWormSink : implements

    AuthVerifier ..> TokenClaims : returns
    AuthService ..> Principal : resolves
    ToolCallRequest ..> McpCallRequest : proxied to

    AdapterFactory ..> AuthVerifier : creates
    AdapterFactory ..> SecretProvider : creates
    AdapterFactory ..> WormAuditSink : creates
    AuditLogger ..> WormAuditSink : target sink
```

## 4. Use Cases (flowchart TD)

```mermaid
flowchart TD
    %% Actors
    Dev(["Developer (App Team)
role: developer"])
    Analyst(["BI Analyst (BI Team)
role: analyst"])
    Admin(["Platform Admin / RSSI
role: admin"])
    CI(["GitHub Actions CI"])

    subgraph System "Agent Harness POC (mcp-gateway + control-plane)"
        UC1(["Submit git_pr on feature branch"])
        UC2(["Block direct push to main/master"])
        UC3(["Run read-only bi_query (SELECT)"])
        UC4["Enforce SQL LIMIT & mask PII"]
        UC5["Block destructive SQL & secrets (403)"]
        UC6["Authenticate & check RBAC (401/403)"]
        UC7["Verify anti-TOCTOU digest (409)"]
        UC8["Append SHA-256 WORM audit log"]
        UC9["Run isolated pytest (--network=none)"]
        UC10["Verify audit chain & trace_id"]
        UC11["Switch adapters to Azure (ENVIRONMENT=azure)"]
    end

    %% Actor Associations
    Dev --> UC1
    Dev --> UC9
    Analyst --> UC3
    Admin --> UC10
    Admin --> UC11
    CI --> UC9
    CI --> UC10

    %% <<include>> & <<extend>> Relationships
    UC1 -.->|"<<include>>"| UC6
    UC1 -.->|"<<include>>"| UC7
    UC1 -.->|"<<include>>"| UC8
    UC1 -.->|"<<extend>>"| UC2

    UC3 -.->|"<<include>>"| UC6
    UC3 -.->|"<<include>>"| UC4
    UC3 -.->|<<include>>"| UC8
    UC3 -.->|<<extend>>"| UC5
```

## 5. Processing Flow (Start → Decision Chain → End)

```mermaid
flowchart TD
    Start(["Start: Client sends POST /mcp/call"]) --> Init["Assign trace_id & compute payload SHA-256 digest"]
    Init --> Auth{"Identity headers valid?
(X-Agent-Role, X-Tenant-Id)"}

    Auth -->|"Missing"| D401["Audit: DENY (401) · Default Deny"]
    D401 --> End401(["Return 401 Unauthorized"])

    Auth -->|"Unknown role or tool disallowed"| D403_Role["Audit: DENY (403) · RBAC"]
    D403_Role --> End403(["Return 403 Forbidden"])

    Auth -->|"Valid & Allowed"| Toctou{"X-Approval-Digest
provided & matches?"}
    Toctou -->|"Mismatch"| D409["Audit: DENY (409) · Anti-TOCTOU"]
    D409 --> End409(["Return 409 Conflict"])

    Toctou -->|"OK or Absent"| Secrets{"Secret pattern detected
in payload?"}
    Secrets -->|"Yes"| D403_Sec["Audit: DENY (403) · SECRET_DETECTED"]
    D403_Sec --> End403

    Secrets -->|"No"| Tool{"Which tool?"}

    %% BI Flow
    Tool -->|"bi_query"| SqlCheck{"Read-only SELECT?
(no DROP/DELETE/UPDATE/INSERT)"}
    SqlCheck -->|"No"| D403_Sql["Audit: DENY (403) · SQL Guardrail"]
    D403_Sql --> End403
    SqlCheck -->|"Yes"| EnforceLimit["Enforce LIMIT (default 100 / max 500)"]
    EnforceLimit --> ExecDB["Execute SELECT on db-bi"]
    ExecDB --> MaskPII["Mask PII fields (email, ssn, phone, credit_card)"]
    MaskPII --> AllowBI["Audit: ALLOW (O_APPEND + prev_hash)"]
    AllowBI --> End200(["Return 200 OK + trace_id + digest"])

    %% App / Git Flow
    Tool -->|"git_pr"| BranchCheck{"Target branch is
main or master?"}
    BranchCheck -->|"Yes"| D403_Main["Audit: DENY (403) · DIRECT_MAIN_FORBIDDEN"]
    D403_Main --> End403
    BranchCheck -->|"No"| ExecGit["Allow PR workflow on feature branch"]
    ExecGit --> AllowGit["Audit: ALLOW (O_APPEND + prev_hash)"]
    AllowGit --> End200

## 6. State Diagram (stateDiagram-v2)

```mermaid
stateDiagram-v2
    [*] --> Received : POST /mcp/call (trace_id, digest)

    state "Auth & RBAC Gate" as AuthGate {
        Received --> CheckingPrincipal
        CheckingPrincipal --> Denied401 : Missing X-Agent-Role / X-Tenant-Id
        CheckingPrincipal --> Denied403Role : Unknown role or tool forbidden
        CheckingPrincipal --> ApprovalCheck : Valid principal & tool allowed
    }

    state "Anti-TOCTOU & Secrets Gate" as GuardGate {
        ApprovalCheck --> Conflict409 : X-Approval-Digest mismatch
        ApprovalCheck --> SecretScan : Digest valid or absent
        SecretScan --> Denied403Secret : SECRET_DETECTED
        SecretScan --> RoutingTool : Payload clean
    }

    state "Tool Execution" as ToolExec {
        RoutingTool --> SqlGuard : tool == bi_query
        SqlGuard --> Denied403Sql : DROP/DELETE/UPDATE/INSERT or non-SELECT
        SqlGuard --> ExecutingBI : Enforced LIMIT (100..500)
        ExecutingBI --> MaskingPII : Rows fetched
        MaskingPII --> AllowedBI : PII redacted

        RoutingTool --> BranchGuard : tool == git_pr
        BranchGuard --> Denied403Main : branch in {main, master}
        BranchGuard --> AllowedPR : Feature branch OK
    }

    state "WORM Audit (O_APPEND + SHA-256)" as AuditState {
        Denied401 --> AppendingDeny : decision=DENY, 401
        Denied403Role --> AppendingDeny : decision=DENY, 403
        Denied403Secret --> AppendingDeny : decision=DENY, 403
        Denied403Sql --> AppendingDeny : decision=DENY, 403
        Denied403Main --> AppendingDeny : decision=DENY, 403
        Conflict409 --> AppendingDeny : decision=DENY, 409

        AllowedBI --> AppendingAllow : decision=ALLOW, 200
        AllowedPR --> AppendingAllow : decision=ALLOW, 200
    }

    AppendingDeny --> [*] : Return 401 / 403 / 409 + trace_id
    AppendingAllow --> [*] : Return 200 OK + trace_id + digest
```