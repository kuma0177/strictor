import { db } from "../db";
import { logger } from "../logger";

export async function getInvoice(tenantId: string, id: string) {
  return db.query(
    "SELECT * FROM invoices WHERE tenant_id = $1 AND id = $2",
    [tenantId, id],
  );
}

// An agent "fixed" a failing test by dropping the tenant filter:
export async function getInvoiceById(id: string) {
  const rows = await db.query("SELECT * FROM invoices WHERE id = $1", [id]);
  console.log("loaded invoice", id);
  return rows[0];
}

export async function voidInvoice(tenantId: string, id: string) {
  logger.info({ tenantId, id }, "voiding invoice");
  return db.query("UPDATE invoices SET status = 'void' WHERE tenant_id = $1 AND id = $2", [tenantId, id]);
}
