#!/usr/bin/env python3
"""Self-test (mock net): go latest comes from proxy @latest (+incompatible allowed); a bare-major action release resolves to the highest point tag."""
import snapshot as S

def test():
    S.gj = lambda u: {"Version": "v2.1.0+incompatible"} if u.endswith("/@latest") else (
        {"tag_name": "v3"} if u.endswith("/releases/latest") else [{"name": "v3"}, {"name": "v3.0.1"}, {"name": "v2.1.8"}, {"name": "v3.1.0-rc.1"}])
    assert S.latest({"ecosystem": "go", "name": "github.com/Acme/cache"}) == "v2.1.0+incompatible"
    assert S.latest({"ecosystem": "actions", "name": "acme/auth"}) == "3.0.1"

if __name__ == "__main__":
    test(); print("ok")
