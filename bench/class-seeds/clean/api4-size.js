const express = require('express');
const router = express.Router();

router.get('/export', async (req, res) => {
  const limit = Math.min(Number(req.query.limit) || 20, 100);
  const rows = await Item.findAll({ limit });
  res.json(rows);
});

router.get('/pad', (req, res) => {
  const size = Number(req.query.size);
  if (size > 4096) return res.sendStatus(400);
  res.send(Buffer.alloc(size));
});
