const express = require('express');
const router = express.Router();

router.get('/export', async (req, res) => {
  const rows = await Item.findAll({ limit: Number(req.query.limit) });
  res.json(rows);
});

router.get('/pad', (req, res) => {
  const buf = Buffer.alloc(Number(req.query.size));
  res.send(buf);
});
