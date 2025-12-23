from dataclasses import dataclass
from typing import List
import pymysql

@dataclass(frozen=True)
class TenantRow:
    id: int
    customer_id: int
    tenant_slug: str
    schema_name: str
    db_host: str
    is_active: bool


def list_active_tenants(conn_global: pymysql.connections.Connection) -> List[TenantRow]:
    sql = """
        SELECT id, customer_id, tenant_slug, schema_name, db_host, is_active
        FROM g_sw.tenants
        WHERE is_active = 1
        ORDER BY id
    """
    cur = conn_global.cursor()
    try:
        cur.execute(sql)
        rows = cur.fetchall()
    finally:
        cur.close()

    out: List[TenantRow] = []
    for (id_, customer_id, tenant_slug, schema_name, db_host, is_active) in rows:
        out.append(
            TenantRow(
                id=int(id_),
                customer_id=int(customer_id),
                tenant_slug=str(tenant_slug),
                schema_name=str(schema_name),
                db_host=str(db_host),
                is_active=bool(is_active),
            )
        )
    return out
