# Log Explainer — FastAPI + Rule-based NLG

A FastAPI microservice that converts structured JSON audit logs into plain English, making them readable for non-technical users.

---

## Problem Statement

Modern applications generate audit logs to track every create, update, and delete operation on database records. These logs are highly structured and machine-readable, but completely opaque to business users, QA teams, or support staff who need to understand what actually happened to a record.

**Example raw log (what the system produces):**
```json
[
  {
    "operation": 2,
    "entity": "Tax",
    "fields": [
      { "key": "Name", "value": "Home Loan Account Tax", "type": 22 },
      { "key": "Price", "value": "10", "type": 22 }
    ],
    "conditions": [
      {
        "condition_type": 1,
        "data": [{ "key": "Id", "value": "d3a02157-ab12-...", "type": 27 }]
      }
    ]
  }
]
```

**What this service produces:**
```
1 operation on Tax record:

1. Updated Tax 'd3a02157': set Name = 'Home Loan Account Tax', Price = '10'
```

---

## Project Structure

```
Log_explainor/
├── main.py          # FastAPI app, endpoint definitions, logging setup
├── models.py        # Pydantic v2 data models for the log structure
├── explainer.py     # Rule-based Natural Language Generation (NLG) engine
└── requirements.txt # Python dependencies
```

---

## Understanding the Log Format

Before diving into the code, it's important to understand the schema of the incoming JSON.

### Operation Codes

| Code | Meaning |
|------|---------|
| `1`  | **Create** — a new record was inserted |
| `2`  | **Update** — an existing record was modified |
| `3`  | **Delete** — a record was removed |

### Field Type Codes

| Code | Meaning |
|------|---------|
| `22` | String / plain text |
| `26` | DateTime (ISO 8601 format) |
| `27` | UUID / GUID |

### Log Structure (top level)

Each log entry has:
- **`operation`** — integer code (1/2/3)
- **`entity`** — the name of the record type, e.g. `"Tax"`, `"User"`, `"Invoice"`
- **`fields`** — array of key-value pairs representing the data being set or returned
- **`conditions`** — array of WHERE-clause-like filters that identify *which* record was targeted (used in Update and Delete)

### Fields vs Conditions

- **`fields`** answer: *what data was written?*
- **`conditions`** answer: *which record was targeted?*

For example, in an Update operation:
- `conditions` contains `Id = 'd3a02157-...'` (find this record)
- `fields` contains `Name = 'Home Loan Account Tax'` (set these values)

---

## File-by-File Explanation

### `models.py` — Data Schemas

Defines the Pydantic v2 models that parse and validate the incoming JSON.

```python
class FieldEntry(BaseModel):
    key: str        # Field name, e.g. "Name", "Price", "Id"
    value: Any      # The field's value — could be string, number, UUID, datetime
    type: int | None = None    # Type code: 22=string, 26=datetime, 27=UUID
    action: int | None = None  # Optional action hint from the log source
```

```python
class Condition(BaseModel):
    condition_type: int | None = None  # Type of condition (e.g. 1 = equality)
    data: list[FieldEntry] = []        # The actual filter fields (e.g. Id = 'xyz')
```

```python
class LogOperation(BaseModel):
    operation: int                  # 1=Create, 2=Update, 3=Delete
    entity: str                     # Record type name
    fields: list[FieldEntry] = []   # Data fields being written
    conditions: list[Condition] = [] # Filters identifying the record
```

**Why Pydantic v2?**
- Automatic JSON parsing and type validation on every request
- Descriptive errors if the input is malformed
- `value: Any` is intentionally flexible — log systems store numbers, strings, UUIDs, and datetimes all as values

---

### `explainer.py` — NLG Engine

This is the core of the service. It contains all the logic to convert structured data into readable English. There is no AI/ML here — it is entirely rule-based, which makes it fast, deterministic, and easy to extend.

#### Constants

```python
SYSTEM_FIELDS = {"CreatedDate", "CreatedBy", "CreatedSource", "ModifiedDate", "ModifiedBy"}
```
These are internal audit metadata fields that are automatically filtered from the main human-readable output (but still used for "created on / by device" metadata in Create sentences).

```python
TYPE_DATETIME = 26
TYPE_UUID = 27
```
Numeric type codes used to decide how to format a field's value.

---

#### `explain_operations(ops)` — Entry Point

```python
def explain_operations(ops: list[LogOperation]) -> tuple[str, list[str]]:
```

This is the only function called from `main.py`. It returns a `(summary, lines)` tuple.

**Summary generation logic:**
- If all operations are on the same entity type (e.g. all `Tax`):
  → `"3 operations on Tax records:"`
- If there are mixed entity types:
  → `"5 operations (3 Tax, 2 User):"`

Each operation is then individually explained and numbered, producing a list like:
```
["1. Updated Tax 'd3a02157': set Name = 'Home Loan'", "2. Created new Tax 'ebe98a6c': ..."]
```

---

#### `_explain_single(op)` — Dispatcher

Routes each operation to the correct handler based on the operation code:

```python
if op.operation == 1:   → _explain_create(...)
elif op.operation == 2: → _explain_update(...)
elif op.operation == 3: → _explain_delete(...)
else:                   → "Unknown operation (X) on Entity"
```

---

#### `_explain_create(entity, fields)` — Create Handler

Builds sentences like:
```
Created new Tax 'ebe98a6c': Name = 'Home Loan Account Tax', Price = '10', created on Oct 22, 2024 at 06:37 UTC by device '5825262c'
```

Steps:
1. Extract the record `Id` from `fields` → shorten to first 8 chars
2. Format all non-system, non-Id fields as `Key = 'Value'` pairs
3. Extract `CreatedDate` → format as human-readable datetime
4. Extract `CreatedBy` → shorten UUID to 8 chars as "device id"
5. Assemble all parts into one sentence

---

#### `_explain_update(entity, fields, conditions)` — Update Handler

Builds sentences like:
```
Updated Tax 'd3a02157': set Name = 'Home Loan Account Tax', Price = '10'
```

Steps:
1. Extract `Id` from **conditions** first (preferred), fallback to fields
2. Format changed fields (skipping system fields)
3. If no fields present, produce just `"Updated Tax 'd3a02157'"`

**Why conditions first?**
In an Update, the `Id` in `conditions` is the record being targeted. The `fields` contain the new values — they may or may not include an `Id` field depending on the log source.

---

#### `_explain_delete(entity, conditions)` — Delete Handler

Builds sentences like:
```
Deleted Tax 'd3a02157'
```

Only the conditions matter here — there are no data fields in a delete. The record is identified purely by its `Id` in the conditions.

---

#### `_format_fields(fields, skip_system, include_types)` — Field Formatter

Iterates over fields and produces `"Key = 'Value'"` pairs joined by commas.

- Always skips the raw `Id` field (shown separately as the record identifier)
- Optionally skips system fields (`CreatedDate`, `CreatedBy`, etc.)
- Calls `_format_value()` on each field for proper type-aware formatting

---

#### `_format_value(f)` — Value Formatter

Decides how to display a field's value based on its type:

| Type | Example Input | Example Output |
|------|--------------|----------------|
| `None` | `None` | `"null"` |
| `26` (datetime) or ISO-like string | `"2024-10-22T06:37:00Z"` | `"Oct 22, 2024 at 06:37 UTC"` |
| `27` (UUID) or UUID-shaped string | `"d3a02157-ab12-4c3d-..."` | `"d3a02157"` |
| Any other | `"Home Loan Account Tax"` | `"Home Loan Account Tax"` |

Importantly, it uses **heuristic fallbacks** — even if the `type` field is missing from the JSON, the service will still detect datetimes (`_looks_like_iso`) and UUIDs (`_looks_like_uuid`) by inspecting the value string.

---

#### `_format_datetime(value)` — Datetime Formatter

```python
"2024-10-22T06:37:00Z"  →  "Oct 22, 2024 at 06:37 UTC"
```

Handles both `Z` suffix and `+00:00` timezone offsets using Python's `datetime.fromisoformat()`. Falls back to the raw string if parsing fails.

---

#### UUID Shortening

Full UUIDs (`d3a02157-ab12-4c3d-9e5f-123456789abc`) are truncated to their first 8 characters (`d3a02157`). This keeps output readable while still being identifiable — log consumers can search the full UUID if needed.

---

### `main.py` — FastAPI Application

#### Logging Setup

```python
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("log_explainer")
```

Uses Python's standard `logging` module (not `print`). Every request logs how many operations were received and whether processing succeeded.

#### Endpoints

**`GET /`** — Health check
```json
{ "status": "ok", "service": "log-explainer" }
```
Used by load balancers, uptime monitors, or just to verify the service is running.

---

**`POST /explain`** — Main endpoint

- **Input:** JSON array of `LogOperation` objects
- **Output:** `ExplainResponse` with `summary` and `operations` fields

```python
class ExplainResponse(BaseModel):
    summary: str           # e.g. "3 operations on Tax records:"
    operations: list[str]  # e.g. ["1. Updated Tax ...", "2. Created new Tax ..."]
```

Error handling:
- `400 Bad Request` — if the operations list is empty
- `500 Internal Server Error` — if the NLG engine throws unexpectedly (logged with full traceback)

---

## Data Flow

```
HTTP POST /explain
        │
        ▼
  FastAPI parses JSON
  → list[LogOperation]  (validated by Pydantic)
        │
        ▼
  explain_operations(ops)
  ├── Build summary header
  └── For each op:
        ├── operation == 1 → _explain_create()
        ├── operation == 2 → _explain_update()
        └── operation == 3 → _explain_delete()
              │
              ▼
        _format_fields()  →  _format_value()
                                ├── _format_datetime()
                                ├── UUID truncation
                                └── raw string
        │
        ▼
  Return (summary, lines)
        │
        ▼
  JSON response: { "summary": "...", "operations": [...] }
```

---

## Setup & Running

### Install dependencies

```bash
pip install -r requirements.txt
```

### Start the server

```bash
uvicorn main:app --reload
```

Server runs at `http://localhost:8000`. Auto-reloads on file changes during development.

### Interactive API docs

FastAPI automatically generates Swagger UI at:
```
http://localhost:8000/docs
```

---

## Sample Request & Response

### Request

`POST http://localhost:8000/explain`

```json
[
  {
    "operation": 2,
    "entity": "Tax",
    "fields": [
      { "key": "Name", "value": "Home Loan Account Tax", "type": 22 },
      { "key": "Price", "value": "10", "type": 22 }
    ],
    "conditions": [
      {
        "condition_type": 1,
        "data": [{ "key": "Id", "value": "d3a02157-ab12-4c3d-9e5f-1234abcd5678", "type": 27 }]
      }
    ]
  },
  {
    "operation": 1,
    "entity": "Tax",
    "fields": [
      { "key": "Id", "value": "ebe98a6c-0011-2233-4455-667788990011", "type": 27 },
      { "key": "Name", "value": "Home Loan Account Tax", "type": 22 },
      { "key": "Price", "value": "10", "type": 22 },
      { "key": "CreatedDate", "value": "2024-10-22T06:37:00Z", "type": 26 },
      { "key": "CreatedBy", "value": "5825262c-aaaa-bbbb-cccc-ddddeeeeffff", "type": 27 }
    ],
    "conditions": []
  },
  {
    "operation": 3,
    "entity": "Tax",
    "fields": [],
    "conditions": [
      {
        "condition_type": 1,
        "data": [{ "key": "Id", "value": "d3a02157-ab12-4c3d-9e5f-1234abcd5678", "type": 27 }]
      }
    ]
  }
]
```

### Response

```json
{
  "summary": "3 operations on Tax records:",
  "operations": [
    "1. Updated Tax 'd3a02157': set Name = 'Home Loan Account Tax', Price = '10'",
    "2. Created new Tax 'ebe98a6c': Name = 'Home Loan Account Tax', Price = '10', created on Oct 22, 2024 at 06:37 UTC by device '5825262c'",
    "3. Deleted Tax 'd3a02157'"
  ]
}
```

---

## Edge Cases Handled

| Scenario | Behavior |
|----------|----------|
| Empty operations list | `400 Bad Request` |
| Unknown operation code (e.g. `5`) | `"Unknown operation (5) on Tax"` |
| Missing `type` field on a UUID value | Auto-detected via regex pattern match |
| Missing `type` field on a datetime | Auto-detected via ISO string heuristic |
| No `Id` in conditions or fields | Record identifier omitted from sentence |
| No data fields on an update | `"Updated Tax 'd3a02157'"` (no "set" clause) |
| Mixed entity types in one request | Summary counts each entity separately |
| `null` field value | Rendered as `'null'` |
| Malformed datetime string | Falls back to raw string value |

---

## Design Decisions

### Why rule-based NLG instead of an LLM?

- **Deterministic** — same input always produces the same output
- **Fast** — no network calls, no model inference latency
- **Zero cost** — no API tokens consumed per request
- **Auditable** — output is fully predictable and testable
- **Offline** — works in air-gapped or restricted environments

For a log explanation use case where the sentence patterns are finite and well-defined, rule-based NLG is the right tool.

### Why truncate UUIDs to 8 characters?

Full UUIDs like `d3a02157-ab12-4c3d-9e5f-1234abcd5678` are noisy in human-readable text. The first 8 hex characters provide enough uniqueness to identify a record visually within a log session, while keeping sentences readable. Users can always look up the full UUID in the system if needed.

### Why filter system fields from the main output?

Fields like `CreatedDate`, `CreatedBy`, `ModifiedDate`, and `ModifiedBy` are audit metadata — not business data. Showing them inline with `Name = '...'` and `Price = '...'` would clutter the output. Instead, they are surfaced in a natural way as part of the sentence structure ("created on ... by device ...").

---

## Dependencies

| Package | Version | Purpose |
|---------|---------|---------|
| `fastapi` | >=0.111.0 | Web framework and request routing |
| `uvicorn[standard]` | >=0.29.0 | ASGI server to run FastAPI |
| `pydantic` | >=2.0.0 | Data validation and JSON parsing |

No external NLP libraries, no database, no AI model — the entire service runs with just these three packages.
