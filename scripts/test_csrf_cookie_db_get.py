"""csrf_cookie_map.py: `session.get(Model, id)` is a database look-up, not a read of the web session, in a FastAPI project that signs in with a bearer class, has no handler or
session cookie in another language and names no sign-in that the browser sends by itself. Every other shape keeps its row. Fictional fixtures; one new file per feature."""
import os
import tempfile
import unittest
from pathlib import Path

from test_csrf_cookie_map import C, CSRF, FLAGS, rows

ITEM = [
    "from fastapi.security import OAuth2PasswordBearer",
    "oauth2 = OAuth2PasswordBearer(tokenUrl='/token')",
    "@router.post('/items/{id}')",
    "def update_item(id: int, session: Session):",
    "    item = session.get(Item, id)",
    "    session.commit()",
]
HANDLER = ("items.py", 6, CSRF)


def app(*extra, line=None, files=None):
    """rows() for ITEM, with line replacing the look-up, extra lines appended and files added beside it."""
    src = ITEM[:4] + [line or ITEM[4]] + ITEM[5:]
    return rows({"items.py": src, **({"extra.py": list(extra)} if extra else {}), **(files or {})})


def login(cookie):
    """A sign-in handler that sets the access_token cookie with the given keyword arguments."""
    return ["@router.post('/login')", "def login(response: Response):", "    response.set_cookie('access_token', make(), %s)" % cookie]


class DbLookUp(unittest.TestCase):
    def test_bearer_sign_in_database_look_up_is_no_session(self):
        for line in (None, "    item = session.get(models.Item, id)", "    item = self.session.get(\n        Item, id)"):
            with self.subTest(line=line):
                self.assertEqual(app(line=line), [])
        self.assertEqual(app(files={".venv/lib/flask/app.py": ["import flask"]}), [])  # an installed package is not the project
        for cls in ("HTTPBearer()", "OAuth2AuthorizationCodeBearer(authorizationUrl='/a', tokenUrl='/t')"):
            with self.subTest(cls=cls):
                self.assertEqual(rows({"items.py": ["", ""] + ITEM[2:], "deps.py": ["scheme = " + cls]}), [])

    def test_no_bearer_class_keeps_the_row(self):
        """No word names these sign-ins (or there is none to see): without a bearer class nothing is discounted."""
        for line in ("x = 1", "def user(x_forwarded_email: str = Header()): return x_forwarded_email", "security = HTTPDigest()", "if scheme.lower() != 'basic': raise AuthenticationError",
                     "uvicorn.run(app, ssl_cert_reqs=ssl.CERT_REQUIRED)", "from quart import session; session['user_id'] = check(form)", "# HTTPBearer is not used here", "head = {'Authorization': 'Bearer ' + key}"):
            with self.subTest(line=line):
                self.assertEqual(rows({"items.py": ["", ""] + ITEM[2:], "extra.py": [line]}), [HANDLER])
        self.assertEqual(rows({"items.py": ["", ""] + ITEM[2:], "web/client.ts": ["const scheme = 'OAuth2PasswordBearer';"]}), [HANDLER])  # a client of some other API

    def test_handler_in_another_language_keeps_every_row(self):
        """The TypeScript handler has its row only through the path segment it shares with the look-up."""
        src = ["app.post('/items/transfer', requireUser, (req, res) => {", "  move(req.body.amount);", "  res.end();", "});"]
        self.assertEqual(app(files={"web/server.ts": src}), [HANDLER, ("web/server.ts", 3, CSRF)])

    def test_session_cookie_in_another_language_keeps_the_row(self):
        """A front server that turns the browser's cookie into the bearer header."""
        for name, line in (("web/middleware.ts", "headers.set('Authorization', 'Bearer ' + request.cookies.get('token').value);"), ("gateway/main.go", 'c, err := r.Cookie("sid")')):
            with self.subTest(name=name):
                self.assertEqual(app(files={name: [line]}), [HANDLER])

    def test_cookie_sign_in_samesite_none_keeps_the_row(self):
        self.assertEqual(app(*login("secure=True, httponly=True, samesite='none'")), [HANDLER])

    def test_cookie_sign_in_without_samesite_keeps_both_rows(self):
        self.assertEqual(app(*login("secure=True, httponly=True")), [("extra.py", 3, FLAGS), HANDLER])

    def test_every_sign_in_word_keeps_the_row(self):
        for word in ("app.add_middleware(SessionMiddleware, same_site='none')", "import flask", "# the Django admin signs in here",
                     "@login_required", "auth = HTTPBasic()", "NAME = 'COOKIE'"):
            with self.subTest(word=word):
                self.assertEqual(app(word), [HANDLER])

    def test_sign_in_word_in_a_test_file_counts(self):
        self.assertEqual(app(files={"tests/test_auth.py": ["client.cookies.clear()"]}), [HANDLER])
        self.assertEqual(app(files={"docs/setup.py": ["# the session cookie"]}), [HANDLER])

    def test_flask_session_key_keeps_the_row(self):
        src = ["from flask import session", "@app.route('/profile', methods=['POST'])", "def profile():", "    uid = session.get('user_id')", "    save(uid)"]
        self.assertEqual(rows({"app.py": src}), [("app.py", 5, CSRF)])

    def test_keys_that_are_no_model_keep_the_row(self):
        for arg in ("USER_KEY, None", "'user'", "key", "keys.USER, None", "Keys.user_id"):
            with self.subTest(arg=arg):
                self.assertEqual(app(line="    uid = session.get(%s)" % arg), [HANDLER])

    def test_python_file_over_the_size_limit_keeps_the_row(self):
        self.assertEqual(app(files={"big.py": ["#" * (1 << 20)]}), [HANDLER])

    def test_broken_link_keeps_the_row(self):
        with tempfile.TemporaryDirectory() as t:
            Path(t, "items.py").write_text("\n".join(ITEM) + "\n", encoding="utf-8")
            Path(t, "tests").mkdir()
            Path(t, "tests", "gone.py").symlink_to("nowhere.py")
            Path(t, "gone.json").symlink_to("nowhere.json")  # outside the skipped folders: it used to end the whole check
            self.assertEqual([r[2] for r in C.analyze(t)[0]], [CSRF])

    @unittest.skipIf(not hasattr(os, "geteuid") or os.geteuid() == 0, "root reads every file")
    def test_unreadable_python_file_keeps_the_row(self):
        with tempfile.TemporaryDirectory() as t:
            Path(t, "items.py").write_text("\n".join(ITEM) + "\n", encoding="utf-8")
            Path(t, "locked.py").write_text("x = 1\n", encoding="utf-8")
            os.chmod(Path(t, "locked.py"), 0)
            self.assertEqual([r[2] for r in C.analyze(t)[0]], [CSRF])

    def test_request_session_keeps_the_row(self):
        for line in ("    uid = request.session['uid']; item = session.get(Item, id)", "    uid = request.session.get(User, None)", "    uid = req.session.get(User, None)"):
            with self.subTest(line=line):
                self.assertEqual(app(line=line), [HANDLER])

    def test_typescript_without_python_is_unchanged(self):
        src = ["router.post('/users/:id', (req, res) => {", "  const u = session.get(User, req.params.id);", "  save(u);", "});"]
        self.assertEqual(rows({"server.ts": src}), [("server.ts", 3, CSRF)])


if __name__ == "__main__":
    unittest.main()
