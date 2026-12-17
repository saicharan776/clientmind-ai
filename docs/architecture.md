# ClientMind AI — System & Security Architecture

## 1. Overview

ClientMind AI is a multi-tenant SaaS platform that gives businesses persistent, structured client memory via **Hindsight Cloud**, paired with **Supabase** (Auth, PostgreSQL + RLS, Storage), **Groq** (`llama-3.3-70b-versatile`), **FastAPI**, and **Next.js**.

## 2. Multi-Tenant & Role-Based Access Control (RBAC)

- **Business Isolation:** Every business record in PostgreSQL carries `business_id` protected by Supabase Row Level Security (RLS) and backend authorization checks.
- **Role Model:**
  - `owner`: Full workspace access, team management, all clients, retention/deletion, memory audit.
  - `employee`: Strict access to *assigned* clients only (`client_assignments` / assigned employee checks).
  - `client`: Client Portal access scoped exclusively to their own client record and explicitly shared items.
- **Zero-Trust Frontend:** The Next.js frontend holds only public Supabase URL and anon key. All privileged operations (Hindsight, Groq, Supabase service-role actions) execute inside the FastAPI backend after JWT and RBAC validation.

## 3. Hindsight Memory Architecture

- **One Memory Bank per Business:** `bank_id = f"biz_{business_id}"`, provisioned via `Hindsight.create_bank`.
- **Client Isolation Within Bank:** All `retain` operations attach deterministic `tags` (`client:{client_id}`, `category:{type}`, `source:{source}`, `interaction:{id}`) and structured `metadata` (`business_id`, `client_id`, `interaction_id`, `timestamp`, `recorded_by`).
- **Retrieval & Synthesis:**
  - `recall` / `arecall`: Factual, historical, and evidence-backed queries filtered strictly by `client:{client_id}`.
  - `reflect` / `areflect`: Multi-interaction synthesis (preference evolution, recurring complaints, next-step recommendations).
- **Auditability:** Every memory operation (`retain`, `recall`, `reflect`, `delete`) is recorded in `memory_audit`.

### Verified `hindsight-client` (`1.3.2`) Signatures & Response Fields

- `Hindsight(base_url, api_key=None, timeout=300.0, user_agent=None, max_attempts=3)`
- `acreate_bank(bank_id, name=None, mission=None, ..., enable_observations=None, ...)` -> `BankProfileResponse`
- `aretain(bank_id, content, timestamp=None, context=None, document_id=None, metadata: dict[str, str] | None = None, tags=None, update_mode=None, retain_async=False, observation_scopes=None, ...)` -> `RetainResponse` (`success`, `bank_id`, `items_count`, `operation_id`, `operation_ids`, `usage`)
- `arecall(bank_id, query, types=None, max_tokens=4096, budget='mid', trace=False, include_entities=False, include_chunks=False, include_source_facts=False, tags=None, tags_match='any', tag_groups=None, ...)` -> `RecallResponse` (`results`, `trace`, `entities`, `chunks`, `source_facts`, `source_facts_truncated`)
  - Note: Use `tags_match='all_strict'` in multi-tenant client queries so untagged or cross-client memories are never returned.
- `areflect(bank_id, query, budget='low', context=None, max_tokens=None, response_schema=None, tags=None, tags_match='any', include_facts=False, tag_groups=None, ...)` -> `ReflectResponse` (`text`, `based_on`, `structured_output`, `structured_output_error`, `usage`, `trace`)
- `alist_memories(bank_id, type=None, search_query=None, ..., limit=100, offset=0, tags=None, tags_match=None, document_id=None, state=None, consolidation_state=None)` -> `ListMemoryUnitsResponse` (`items`, `total`, `limit`, `offset`)
- `aget_memory(bank_id, memory_id)` -> `MemoryUnitResponse` (`id`, `text`, `context`, `var_date`, `type`, `tags`, `metadata`, `state`, `history`, `source_memory_ids`, `source_memories`, ...)

## 4. Security & Untrusted Input Boundaries

- Uploaded documents (`.pdf`, `.docx`, `.txt`) and conversation logs are treated as untrusted data and isolated from system instructions in LLM prompts.
- External communications (emails, follow-up messages) require explicit human approval before dispatch.
- Credentials (`SUPABASE_SERVICE_ROLE_KEY`, `GROQ_API_KEY`, `HINDSIGHT_API_KEY`) live exclusively in `backend/.env` and server secret managers.

## Client activity

The client panel loads records through FastAPI. Scope resolves the workspace and authorized client before filtering by both IDs. Assistant history is also filtered by user. The browser sends files to FastAPI for extraction and private storage. No model is called at upload. The PostgreSQL approval function changes an extracted row to verified and inserts the reviewed interaction in the same transaction. Hindsight delivery runs after commit, with failed deliveries retried from the timeline. The assistant combines recalled facts with recent task records for Groq. Drafts have no outbound send action.
