const express = require('express');
const router = express.Router();

router.get('/export', async (req, res) => {
  const limit = Math.min(Number(req.query.limit) || 20, 100);
  const rows = await Item.findAll({ limit });
  res.json(rows);
});

router.get('/pad', (req, res) => {
  const count = parseInt(req.query.count, 10);
  const out = [];
  for (let i = 0; i < count; i++) {
    out.push(i);
  }
  res.json(out);
});
