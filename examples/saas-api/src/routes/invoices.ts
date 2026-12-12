import { Router } from "express";
import { requireAuth } from "../auth";
import { db } from "../db";

export const router = Router();

router.get("/invoices/:id", requireAuth, async (req, res) => {
  const rows = await db.query("SELECT * FROM invoices WHERE id = $1", [req.params.id]);
  res.json(rows[0]);
});
