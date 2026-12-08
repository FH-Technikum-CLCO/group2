# Lab 3 – Teammate & AI Agent Handoff Guide (PR #2 & PR #3)

This document is the single source of truth for completing **PR #2** (`lab3/todo-auth-features`) and **PR #3** (`lab3/monitoring`) after **PR #1** (`lab3/base-todo`) has been merged into `main`. It is written so both teammates and their AI coding agents (Claude / Gemini) can start immediately without guessing architecture or constraints.

---

## 0. Shared Rules & Constraints (Read First!)

1. **Wait for PR #1 merge, then branch off fresh `main`:**
   ```bash
   git checkout main
   git pull origin main
   git checkout -b <your-branch-name>
   ```
   Never commit directly to `main`.
2. **PR #2 and PR #3 can run in parallel:**
   - PR #2 touches **only Python app code** (`labs/lab3/app/`) + docs (no Terraform changes).
   - PR #3 touches **Terraform** (`labs/lab3/*.tf`) + a **small, isolated telemetry module** (`labs/lab3/app/telemetry.py`) + 2–3 lines in `main.py` / `requirements.txt` + docs.
   - Whichever PR merges second simply runs `git pull origin main`, resolves any tiny conflict in `requirements.txt` / `main.py` / `docs/lab3-documentation.md`, and merges.
3. **Hard Azure & Security Constraints:**
   - **Region:** Always **`germanywestcentral`** (allowed across all teammates' subscriptions). Do **not** use `austriaeast`.
   - **No secrets in git or code:** Never commit Azure IDs, keys, passwords, or connection strings. Never touch `local/`.
   - **No `-auto-approve` in workflows:** Do not weaken `.github/workflows/lab3-terraform.yml` (`azure-apply` approval gate by `Manu-Zaser`).
   - **Managed Identity only:** The Web App authenticates to Azure Table Storage and Key Vault via `DefaultAzureCredential()`. Do not introduce storage account keys.
   - **Do not break `GET /health`:** The CI/CD `deploy-app` job smoke-tests `GET /health` unauthenticated after every deploy. `GET /health` must always remain public and return HTTP `200` JSON.
   - **Python stdlib shadowing:** Never name a module in `labs/lab3/app/` after a Python standard-library module (e.g., never create `secrets.py`, `logging.py`, `json.py`, `http.py`).
   - **Pure-Python dependencies preferred:** App Service Linux (`F1` Free Tier, Python 3.12) builds dependencies with Oryx during zip deployment. Prefer pure-Python packages or packages with guaranteed Linux wheels to avoid slow/failing C builds.
4. **Already provisioned & ready in Azure (from PR #1 & prep):**
   - Resource providers `Microsoft.Web`, `Microsoft.KeyVault`, `Microsoft.Storage`, `Microsoft.OperationalInsights`, and `microsoft.insights` are **all `Registered`**.
   - Remote state: `rg-terraform-state` / `terraformcloudcomp` / `tfstate` / `lab3.tfstate` (RBAC auth, all teammates have *Storage Blob Data Contributor*).
   - Managed identity `id-group2-github` has *Contributor*, *Role Based Access Control Administrator*, *Key Vault Secrets Officer* (subscription), and *Storage Blob Data Contributor* (state storage).
   - GitHub environment `azure-apply` requires approval from `Manu-Zaser` (restricted to `main`).

### Local Verification Commands (Run Before Pushing!)

**Python tests (from repo root):**
```bash
cd labs/lab3/app
python -m venv .venv
# Windows PowerShell: .\.venv\Scripts\Activate.ps1
# macOS / Linux:      source .venv/bin/activate
pip install -r requirements-dev.txt
# Windows PowerShell: $env:PYTHONPATH="."; pytest -v
# macOS / Linux:      PYTHONPATH=. pytest -v
```

**Terraform checks (only needed if you changed `labs/lab3/*.tf`):**
```bash
cd labs/lab3
terraform fmt -check -recursive -diff
terraform init -backend=false -input=false
terraform validate
tflint --init && tflint --format compact
```

---

## 1. Briefing for PR #2 – Login, User Isolation & ToDo Features

- **Branch:** `lab3/todo-auth-features`
- **Goal:** Upgrade the base single-partition ToDo app from PR #1 into a **multi-user ToDo app** with registration, login/logout via Key Vault-signed `HttpOnly` session cookies, strict per-user isolation, toggle done/open, and status filtering (*All / Open / Done*).
- **Terraform changes needed:** **None.** PR #1 already created everything required:
  - Storage Table `users` (env var `USERS_TABLE_NAME`, default `"users"`, same `STORAGE_TABLE_ENDPOINT` & Managed Identity with *Storage Table Data Contributor*).
  - Key Vault secret `session-secret`, already loaded at startup into `request.app.state.session_secret` via `labs/lab3/app/keyvault.py` (with automatic local ephemeral fallback when `KEY_VAULT_URL` is unset).
  - Table `todos` already stores `PartitionKey` (owner), `RowKey` (id), `title`, `completed` (`bool`), `created_at`.
  - `TodoRepository` already accepts an `owner: str` parameter!

### Scope & Files to Create / Update

1. **`labs/lab3/app/requirements.txt`**
   - Add `itsdangerous>=2.2.0,<3.0.0` (pure Python, standard library for signed cookies via `URLSafeTimedSerializer`).
   - For password hashing, use Python's stdlib `hashlib.scrypt` + `os.urandom(16)` salt + `hmac.compare_digest` (zero native build risk on Oryx, cryptographically strong).
2. **`labs/lab3/app/auth.py` (new file)**
   - `hash_password(password: str) -> str` and `verify_password(password: str, stored_hash: str) -> bool` using `hashlib.scrypt` + per-user random salt + constant-time comparison.
   - `create_session_token(username: str, secret: str) -> str` and `verify_session_token(token: str, secret: str, max_age_seconds: int = 86400) -> str | None` using `itsdangerous.URLSafeTimedSerializer`.
   - Cookie helper constants: cookie name `todo_session`, `httponly=True`, `samesite="lax"`, `secure` enabled automatically when `request.url.scheme == "https"` (or `X-Forwarded-Proto == "https"` behind Azure App Service proxy!), `max_age=86400`.
   - FastAPI dependency `get_current_user(request: Request) -> str` (raises HTTP `401` if cookie is missing/invalid/expired).
3. **`labs/lab3/app/storage.py`**
   - Extend `TodoRepository` (`InMemoryTodoRepository` + `AzureTableTodoRepository`):
     - Add `async def update_todo(self, todo_id: str, completed: bool, owner: str) -> TodoResponse | None` (uses `TableClient.update_entity` with `UpdateMode.MERGE` after checking entity exists in `owner`'s partition; returns `None` on `ResourceNotFoundError`).
     - Support optional status filtering (`all` / `open` / `done`) in `list_todos` or at the API layer.
   - Add `UserRepository` protocol + `InMemoryUserRepository` + `AzureTableUserRepository`:
     - Uses `USERS_TABLE_NAME` (`"users"`) with `PartitionKey = "user"`, `RowKey = username_lower`, `password_hash`, `created_at`.
     - `create_user(username, password_hash)` raises a `UserAlreadyExistsError` on `ResourceExistsError` (atomic uniqueness in Table Storage!).
     - `get_user(username)` returns user record or `None`.
   - Add factory `create_user_repository(settings: Settings) -> UserRepository`.
4. **`labs/lab3/app/schemas.py`**
   - Add `AuthCredentials`: `username` (stripped, lowercase-normalized, 3–32 chars matching `^[a-z0-9_-]+$` — also safe as Azure Table Storage `PartitionKey`/`RowKey`!), `password` (6–128 chars).
   - Add `UserResponse(username: str)`.
   - Add `TodoUpdate(completed: bool)`.
5. **`labs/lab3/app/main.py`**
   - Initialize `application.state.user_repo` in `lifespan` (and allow injecting `user_repo` in `create_app()` for tests, just like `todo_repo`).
   - Add Auth endpoints:
     - `POST /api/auth/register` → creates user (`409 Conflict` if username taken), sets signed `HttpOnly` session cookie, returns `201` + `UserResponse`.
     - `POST /api/auth/login` → verifies credentials (`401 Unauthorized` on mismatch), sets signed `HttpOnly` session cookie, returns `200` + `UserResponse`.
     - `POST /api/auth/logout` → clears session cookie, returns `204`.
     - `GET /api/auth/me` → returns current `UserResponse` (`401` if not logged in).
   - Update ToDo endpoints to require `current_user: CurrentUserDep` and pass `owner=current_user`:
     - `GET /api/todos` (optional query param `status: Literal["all", "open", "done"] = "all"`).
     - `POST /api/todos` (creates item in `owner=current_user`).
     - `PATCH /api/todos/{todo_id}` (toggles `completed`, returns updated `TodoResponse` or `404`).
     - `DELETE /api/todos/{todo_id}` (deletes only inside `owner=current_user`, returns `204` or `404`).
   - Keep `GET /` and `GET /health` unauthenticated!
6. **`labs/lab3/app/static/index.html`**
   - On page load, call `GET /api/auth/me`:
     - If `401`: show clean **Login / Register** card (toggle tabs or two clear actions).
     - If `200`: show logged-in header (`Signed in as <username>` + **Logout** button) and the ToDo card.
   - Inside the ToDo card:
     - Add form (existing), **Filter bar** (*All / Open / Done*) with item counter, checkbox on each ToDo row to toggle `completed` (`PATCH /api/todos/{id}`), visual strikethrough/muted styling for done items, and Delete button.
   - Keep using `textContent` (never `innerHTML` with user-supplied data).
7. **`labs/lab3/app/tests/test_app.py`**
   - Update existing tests to register/login first, and add tests for:
     - Unauthenticated access to `/api/todos` returns `401`, while `/health` and `/` remain `200`.
     - Register, duplicate username (`409`), logout, login, invalid password (`401`).
     - Toggle `completed` (`PATCH /api/todos/{id}`) + `GET /api/todos?status=open|done|all`.
     - **User isolation test:** User A creates a ToDo; User B gets `[]` on `GET /api/todos` and `404` when attempting to `PATCH` or `DELETE` User A's ToDo ID.
8. **`docs/lab3-documentation.md`**
   - Add a chronological walkthrough step documenting PR #2 and check off the PR #2 progress item.

### Acceptance Criteria (PR #2)
- [ ] All `pytest -v` tests pass locally and in GitHub Actions (`App Test (FastAPI)`).
- [ ] `GET /health` remains public (`200 OK`) and CI `deploy-app` smoke check passes after merge to `main`.
- [ ] Note: Because PR #2 has no Terraform changes, `Approve apply` and `Terraform Apply` are automatically skipped on `main` and `Deploy FastAPI App` deploys straight to Azure!
- [ ] Manual live check on the deployed Azure URL: register User A → add/toggle/filter/delete ToDos → reload page (persists in Azure Table Storage) → logout → register User B → verify User B sees an empty list (strict isolation).

---

## 2. Briefing for PR #3 – Monitoring & Observability (Log Analytics + Application Insights)

- **Branch:** `lab3/monitoring`
- **Goal:** Provision an Azure **Log Analytics Workspace** and **Application Insights** instance via Terraform, connect the Linux Web App to Application Insights, and wire OpenTelemetry instrumentation into FastAPI so live HTTP requests, dependencies (Table Storage & Key Vault), errors, and the **Application Map** appear in the Azure Portal.
- **Azure prerequisite already verified:** Both `Microsoft.OperationalInsights` and `microsoft.insights` are `Registered`.

### Scope & Files to Create / Update

1. **`labs/lab3/main.tf`**
   - Add **Log Analytics Workspace**:
     ```hcl
     resource "azurerm_log_analytics_workspace" "this" {
       name                = "log-${var.project}-${var.environment}"
       location            = azurerm_resource_group.this.location
       resource_group_name = azurerm_resource_group.this.name
       sku                 = "PerGB2018"
       retention_in_days   = 30
       tags                = local.tags
     }
     ```
   - Add **Application Insights** (workspace-based, linked to the Log Analytics Workspace):
     ```hcl
     resource "azurerm_application_insights" "this" {
       name                = "appi-${var.project}-${var.environment}"
       location            = azurerm_resource_group.this.location
       resource_group_name = azurerm_resource_group.this.name
       workspace_id        = azurerm_log_analytics_workspace.this.id
       application_type    = "web"
       tags                = local.tags
     }
     ```
   - In `azurerm_linux_web_app.this.app_settings`, add:
     ```hcl
     APPLICATIONINSIGHTS_CONNECTION_STRING = azurerm_application_insights.this.connection_string
     OTEL_SERVICE_NAME                     = "group2-lab3-todo"
     ```
     (Keep all existing `app_settings` intact!)
2. **`labs/lab3/outputs.tf`**
   - Add `log_analytics_workspace_name` and `application_insights_name` outputs. (Do **not** expose `connection_string` as a non-sensitive output.)
3. **`labs/lab3/app/requirements.txt`**
   - Add `azure-monitor-opentelemetry>=1.6.0,<2.0.0`.
   - Note: `azure-monitor-opentelemetry` automatically instruments FastAPI/ASGI, `urllib3`/`requests` (used by Azure Storage & Key Vault SDKs), and Python logging!
4. **`labs/lab3/app/config.py`**
   - Add `appinsights_connection_string: str = ""` loaded from `APPLICATIONINSIGHTS_CONNECTION_STRING`.
5. **`labs/lab3/app/telemetry.py` (new, isolated file to prevent merge conflicts with PR #2!)**
   - Provide `configure_telemetry(settings: Settings) -> str`:
     - If `settings.appinsights_connection_string` is empty → return `"local"` (no Azure SDK calls during local dev or `pytest`).
     - Otherwise, inside a `try/except`, call `azure.monitor.opentelemetry.configure_azure_monitor(connection_string=settings.appinsights_connection_string)` and return `"connected"`. On failure, log a warning and return `"degraded"` so monitoring issues can never crash the app.
   - Ensure it is idempotent (guard with a module-level flag so calling `create_app()` multiple times in tests never double-configures OpenTelemetry).
6. **`labs/lab3/app/main.py` & `labs/lab3/app/schemas.py`**
   - Call `configure_telemetry(app_settings)` during `create_app()` / `lifespan` (minimal 2–3 line change to keep merge conflicts with PR #2 near zero!).
   - Optionally expose `telemetry: str` in `HealthResponse` (`"connected"` | `"local"` | `"degraded"`) — update `test_health_reports_local_backends` in `tests/test_app.py` accordingly if you add the field.
7. **`labs/lab3/app/tests/test_app.py`**
   - Add unit test verifying `configure_telemetry(Settings())` returns `"local"` without errors when no connection string is configured, and `/health` returns `200`.
8. **`docs/lab3-documentation.md`**
   - Add a chronological walkthrough step documenting PR #3, the Terraform plan (`+2 to add, ~1 to change`), and how to view requests & the *Application Map* in Azure Portal.

### Acceptance Criteria (PR #3)
- [ ] `terraform fmt -check`, `terraform validate`, and `tflint` pass with 0 findings.
- [ ] `pytest -v` passes locally and in GitHub Actions.
- [ ] PR plan comment shows `+2 to add` (`azurerm_log_analytics_workspace.this`, `azurerm_application_insights.this`) and `~1 to change` (`azurerm_linux_web_app.this` adding `APPLICATIONINSIGHTS_CONNECTION_STRING` and `OTEL_SERVICE_NAME`), `0 to destroy`.
- [ ] After merging to `main`, **Manuel (`Manu-Zaser`) approves `azure-apply`** → `Terraform Apply` + `Deploy FastAPI App` succeed and `/health` passes.
- [ ] Manual live check in Azure Portal: generate traffic on the Web App → open `appi-group2-lab3` → verify live requests appear under **Transaction search / Failures / Performance** and connected nodes (Web App → Table Storage & Key Vault) appear in the **Application Map** (note: Application Insights data can take 2–5 minutes to show up after first requests).
