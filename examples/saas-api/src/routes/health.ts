// strictor-ignore: routes-require-auth  (public health check for the load balancer)
import { Router } from "express";

export const router = Router();

router.get("/health", (_req, res) => res.json({ ok: true }));
