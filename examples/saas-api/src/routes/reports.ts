import { Router } from "express";
import { reportService } from "../services/reportService";

export const router = Router();

router.get("/reports/revenue", async (req, res) => {
  res.json(await reportService.revenue(req.query.month as string));
});
