# ACIS V6 Subphase 6.1 — Authentication Security Report

## 1. Baseline vs Hardened State

| Control | Before (Phase 5.8) | After (Subphase 6.1) |
|---|---|---|
| **Signing Secret** | `_DEFAULT_DEV_SECRET` fallback in all environments | `resolve_auth_secret()` fails closed (`RuntimeError`) outside `local_dev` if `ACIS_AUTH_SECRET` is missing, `< 32` chars, or matches `DEV_DEFAULT_AUTH_SECRET` |
| **Startup Check** | None | `_lifespan` in `app/main.py` calls `validate_startup_auth_config()` |
| **Password Hashing** | `hashlib.scrypt` (`n=16384, r=8, p=1`) + 16-byte random salt + `hmac.compare_digest` | Preserved; admin creation/reset enforces `min_length=8` |
| **Token Claims** | `sub`, `username`, `role`, `iat`, `exp` | Added cryptographic `jti` (`secrets.token_hex(16)`) |
| **Role Change / Deactivation** | Checked `is_active` only | Checks `is_token_revoked(db, jti)`, `user.is_active`, AND `user.role == payload["role"]` |
| **Error Exposure** | Exception string in `401` detail | Generic `"Invalid or expired authentication token"` / `"Invalid username or password"` |

---

## 2. Production Secret Configuration Instructions

Set environment variables outside source control (never commit `.env` or secrets):
```powershell
$env:ENVIRONMENT = "production"
$env:ACIS_AUTH_SECRET = "<32+-char-cryptographically-random-secret>"
```
