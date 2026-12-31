#!/usr/bin/env python3
"""Tests: http_timeout_map.py reads an `@nextcloud/...` import as browser code, unless the path or a Node import says server."""
import sys
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / ".claude/skills/deep-code-review/scripts"))
import http_timeout_map as h  # noqa: E402

CALL = "export const f = (url) => axios.get(url)\n"
NC = "import axios from '@nextcloud/axios'\n" + CALL


class Nextcloud(unittest.TestCase):
    def rows(self, text, rel="apps/settings/src/service/EmailService.js"):
        return len(h.scan_file(rel, text))

    def test_browser_file_is_silent(self):
        self.assertEqual(self.rows(NC), 0)

    def test_server_path_still_reports(self):
        for rel in ("server/mail.js", "src/pages/api/mail.js", "app/api/mail/route.ts", "src/mail.server.ts"):
            self.assertEqual(self.rows(NC, rel), 1, rel)

    def test_node_import_still_reports(self):
        for line in ("import fs from 'node:fs'", "const express = require('express')", "import http from 'http'",
                     "import { readFile } from 'fs/promises'"):
            self.assertEqual(self.rows(line + "\n" + NC), 1, line)

    def test_a_comment_is_no_import(self):
        self.assertEqual(self.rows("// import x from '@nextcloud/x'\n" + CALL), 1)

    def test_vue_and_generate_url_are_no_browser_sign(self):
        self.assertEqual(self.rows("import { createSSRApp } from 'vue'\n" + CALL), 1)
        self.assertEqual(self.rows("const u = generateUrl('/x')\n" + CALL), 1)


if __name__ == "__main__":
    unittest.main()
