# RESTful API Automation & Task Tracker

A scalable Django REST Framework (DRF) backend engineered for task management and asynchronous automation pipelines, featuring JWT authentication, strict payload validation, custom metadata pagination, multi-parameter filtering, atomic execution triggers, and interactive OpenAPI 3 (Swagger) documentation.

## Key Engineering Highlights
- **Stateless JWT Authentication (`accounts`):** Registration with Django password validation, `SimpleJWT` access/refresh token endpoints, and `/api/auth/me/` profile introspection.
- **Strict Tenant Isolation (`tasks/permissions.py`):** Queryset scoping combined with `IsTaskOwner` object-level permissions guarantees zero cross-user data leakage.
- **Async Payload Validation Pipeline (`tasks/validators.py`):** Type-specific contract enforcement before task persistence:
  - `WEBHOOK`: Validates HTTP/HTTPS URL, allowed HTTP verb (`GET`/`POST`/`PUT`/`PATCH`), and header dictionary structure.
  - `EMAIL_REPORT`: Enforces valid email address and non-empty subject.
  - `DATA_SYNC`: Enforces `source`, `target`, and bounded `batch_size` (`1..1000`).
- **Atomic Execution & Retry Budgets (`/api/tasks/{id}/trigger/`):** Uses `transaction.atomic()` + `select_for_update()` row locking to safely increment `retry_count`, enforce `max_retries`, transition exhausted tasks to `FAILED`, and persist immutable `TaskExecutionLog` records.
- **Custom Pagination, Filtering & Single-Query Metrics:** Structured pagination metadata (`total_items`, `total_pages`, `current_page`, `page_size`), `django-filter` (`status`, `priority`, `task_type`, `due_before`, `due_after`, `is_overdue`), and a single-SQL-query `/api/tasks/metrics/` aggregation endpoint.

## API Endpoints Overview

| Method | Endpoint | Purpose |
| :--- | :--- | :--- |
| `POST` | `/api/auth/register/` | Register a new user account |
| `POST` | `/api/auth/token/` | Obtain JWT access & refresh tokens |
| `POST` | `/api/auth/token/refresh/` | Refresh JWT access token |
| `GET` | `/api/auth/me/` | Retrieve authenticated user profile |
| `GET` / `POST` | `/api/tasks/` | List (paginated/filtered) or create tasks |
| `GET` / `PATCH` / `DELETE` | `/api/tasks/{id}/` | Retrieve, update, or delete an owned task |
| `POST` | `/api/tasks/{id}/trigger/` | Atomically dispatch task run & log execution |
| `GET` | `/api/tasks/metrics/` | Aggregated task counts & overdue summary |
| `GET` | `/api/docs/` | Interactive Swagger UI (OpenAPI 3) |

## Quick Start (Local)

```bash
git clone [https://github.com/abhisheksharma-it/task-tracker-api.git](https://github.com/abhisheksharma-it/task-tracker-api.git)
cd task-tracker-api
python -m venv venv
# Windows: .\venv\Scripts\activate | Linux/Mac: source venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver