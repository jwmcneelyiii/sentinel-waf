| t4m        | cmd                                                                       | purpose                                                      |
| ---------- | ------------------------------------------------------------------------- | ------------------------------------------------------------ |
| altrev    | `alembic -c backend/alembic/tenant/alembic.ini revision -m "<message>"`           | Create a **new tenant migration revision**                   |
|            | `alembic -c backend/alembic/global/alembic.ini revision -m "<message>"`           | Create a **new global schema migration**                     |
| tenupdev   | `python -m ops.tenant_migrate --pipe dev`                                 | Upgrade **all tenant schemas** in the dev environment        |
| tendowndev | `python -m ops.tenant_migrate --pipe dev --mode downgrade --target <rev>` | Downgrade tenant schemas to a specific revision              |
|            | `python -m ops.tenant_migrate --pipe dev --mode upgrade --target <rev>`   | Upgrade tenant schemas to a **specific revision**            |
|            | `python -m ops.tenant_migrate --pipe dev --dry-run`                       | Show what tenant migrations **would run**, without executing |
|            | `alembic -c backend/alembic/tenant/alembic.ini current`                           | Show **current revision(s)** applied to tenant schema        |
|            | `alembic -c backend/alembic/global/alembic.ini current`                           | Show current revision applied to **global schema**           |
|            | `alembic -c backend/alembic/tenant/alembic.ini history`                           | Show full **tenant migration history**                       |
|            | `alembic -c backend/alembic/global/alembic.ini history`                           | Show full **global migration history**                       |
|            | `alembic -c backend/alembic/tenant/alembic.ini upgrade head`                      | Manually upgrade tenant schema to **latest revision**        |
|            | `alembic -c backend/alembic/global/alembic.ini -x pipe=dev upgrade head`                      | Manually upgrade global schema to **latest revision**        |
|            | `alembic -c backend/alembic/tenant/alembic.ini downgrade -1`                      | Roll back **one tenant migration**                           |
|            | `alembic -c backend/alembic/global/alembic.ini downgrade -1`                      | Roll back **one global migration**                           |
|            | `alembic -c backend/alembic/tenant/alembic.ini show <rev>`                        | Show details of a **specific tenant migration**              |
|            | `alembic -c backend/alembic/global/alembic.ini show <rev>`                        | Show details of a specific global migration                  |
