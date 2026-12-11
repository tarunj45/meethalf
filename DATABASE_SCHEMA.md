# Database schema

```mermaid
erDiagram
  ROOMS ||--o{ SESSIONS : scopes_guest
  ROOMS {
    text id PK
    text invite_hash UK
    bigint expires
    text data
  }
  ACCOUNTS {
    text id PK
    text email UK
    text name
    text google_sub UK
  }
  SESSIONS {
    text token_hash PK
    text identity
    text scope FK
    bigint expires
  }
  OTP {
    text email PK
    text digest
    bigint issued
    integer attempts
  }
  OAUTH_FLOW {
    text state_hash PK
    text verifier
    text nonce
    bigint expires
  }
```

Migrations live in `migrations/`. Both engines apply `001_initial.sql` on startup. PostgreSQL also applies `002_postgis.sql` and requires an account authorized to enable the PostGIS extension. It creates a spatially indexed venue table reserved for a future persisted venue index. Current venue discovery comes from the adapter. Room membership, origins, result snapshots, votes and finalization live in a small JSON aggregate. The domain code serializes writes and updates it atomically. Guest sessions have a cascading room foreign key. Registered sessions map to accounts through domain logic.

Coordinates use WGS 84 stored as latitude then longitude. Geography columns use SRID 4326 and the database constructor order is longitude then latitude. Timestamps use epoch seconds or ISO 8601 UTC. Back up SQLite with its online backup API or stop writes first. Use `pg_dump` / `pg_restore` for PostgreSQL. Back up and test restore before applying schema changes. The initial migrations are additive; a rollback to a new empty instance is destructive and requires a backup.
