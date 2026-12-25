from datetime import datetime, timedelta, timezone
import json
import os
import secrets
import tempfile
import threading
from typing import Any, Dict, Optional, Tuple

from fastapi import HTTPException, Request, Response


_PUBLIC_KEY_ISSUANCE_DAILY_LIMIT = 10
_AUTOCOMPLETE_DAILY_LIMIT = 500


def _parse_positive_int(raw: Optional[str], default: int) -> int:
    if raw is None or not raw.strip():
        return default
    try:
        val = int(raw.strip())
        return val if val > 0 else default
    except ValueError:
        return default


def _utc_today_and_retry_after() -> Tuple[str, int]:
    now = datetime.now(timezone.utc)
    today = now.strftime("%Y-%m-%d")
    tomorrow = (now + timedelta(days=1)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    retry_after = max(1, int((tomorrow - now).total_seconds()))
    return today, retry_after


def _extract_bearer_or_api_key(request: Request) -> Optional[str]:
    x_api_key = request.headers.get("x-api-key")
    if x_api_key and x_api_key.strip():
        return x_api_key.strip()

    auth_header = request.headers.get("authorization")
    if auth_header:
        parts = auth_header.strip().split(None, 1)
        if len(parts) == 2 and parts[0].lower() == "bearer" and parts[1].strip():
            return parts[1].strip()
    return None


def _extract_admin_candidate(request: Request) -> Optional[str]:
    x_admin_key = request.headers.get("x-admin-key")
    if x_admin_key and x_admin_key.strip():
        return x_admin_key.strip()
    return _extract_bearer_or_api_key(request)


class AuthService:
    """Thread-safe API key store and daily UTC rate limiter."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._static_keys: Dict[str, Dict[str, Any]] = {}
        self._dynamic_keys: Dict[str, Dict[str, Any]] = {}
        self._showcase_key: str = ""
        self._admin_key: str = ""
        self._keys_file: str = ""
        self._rate_limit_daily: int = 100
        self._showcase_ip_daily_limit: int = 100
        self._allow_public_key_issuance: bool = False
        self._trust_proxy: bool = False
        self._usage: Dict[Tuple[str, str], int] = {}
        self.reload_from_env()

    def reload_from_env(self) -> None:
        with self._lock:
            self._rate_limit_daily = _parse_positive_int(
                os.environ.get("FINSEARCH_RATE_LIMIT_DAILY"), 100
            )
            self._showcase_ip_daily_limit = _parse_positive_int(
                os.environ.get("FINSEARCH_SHOWCASE_IP_DAILY_LIMIT"), 100
            )
            self._showcase_key = os.environ.get("FINSEARCH_SHOWCASE_API_KEY", "").strip()
            self._admin_key = os.environ.get("FINSEARCH_ADMIN_KEY", "").strip()
            self._keys_file = os.environ.get("FINSEARCH_KEYS_FILE", "").strip()
            self._allow_public_key_issuance = (
                os.environ.get("FINSEARCH_ALLOW_PUBLIC_KEY_ISSUANCE", "")
                .strip()
                .lower()
                == "true"
            )
            self._trust_proxy = (
                os.environ.get("FINSEARCH_TRUST_PROXY", "").strip().lower() == "true"
            )

            self._static_keys = {}
            raw_api_keys = os.environ.get("FINSEARCH_API_KEYS", "")
            for raw_key in raw_api_keys.split(","):
                cleaned = raw_key.strip()
                if cleaned:
                    self._static_keys[cleaned] = {
                        "tier": "free",
                        "label": None,
                        "daily_limit": self._rate_limit_daily,
                    }

            self._dynamic_keys = {}
            if self._keys_file and os.path.exists(self._keys_file):
                self._load_keys_file_locked()

            self._usage.clear()

    def _load_keys_file_locked(self) -> None:
        try:
            with open(self._keys_file, "r", encoding="utf-8") as handle:
                content = handle.read().strip()
            if not content:
                return
            data = json.loads(content)
            if isinstance(data, dict):
                for key, record in data.items():
                    if isinstance(key, str) and key and isinstance(record, dict):
                        self._dynamic_keys[key] = {
                            "tier": str(record.get("tier", "free")),
                            "label": record.get("label"),
                            "daily_limit": int(
                                record.get("daily_limit", self._rate_limit_daily)
                            ),
                        }
        except (OSError, ValueError, TypeError) as exc:
            print(f"[FinSearch] Warning: Failed to load FINSEARCH_KEYS_FILE: {exc}")

    def _save_keys_file_locked(self) -> None:
        if not self._keys_file:
            return
        parent_dir = os.path.dirname(os.path.abspath(self._keys_file))
        os.makedirs(parent_dir, exist_ok=True)
        fd, tmp_path = tempfile.mkstemp(prefix=".keys_", suffix=".tmp", dir=parent_dir)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(self._dynamic_keys, handle, indent=2, sort_keys=True)
            os.replace(tmp_path, self._keys_file)
        except Exception:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
            raise

    def _resolve_key_locked(self, token: str) -> Optional[Dict[str, Any]]:
        if self._admin_key and secrets.compare_digest(token, self._admin_key):
            return {
                "api_key": token,
                "tier": "admin",
                "label": "admin",
                "daily_limit": None,
            }
        if self._showcase_key and secrets.compare_digest(token, self._showcase_key):
            return {
                "api_key": token,
                "tier": "showcase",
                "label": "showcase",
                "daily_limit": self._showcase_ip_daily_limit,
            }
        static_record = self._static_keys.get(token)
        if static_record is not None:
            return {"api_key": token, **static_record}
        dynamic_record = self._dynamic_keys.get(token)
        if dynamic_record is not None:
            return {"api_key": token, **dynamic_record}
        return None

    def _consume_rate_limit_locked(
        self, bucket_id: str, limit: int, response: Optional[Response]
    ) -> None:
        today, retry_after = _utc_today_and_retry_after()

        # Evict stale UTC date buckets so memory stays bounded.
        stale_keys = [k for k in self._usage if k[1] != today]
        for k in stale_keys:
            del self._usage[k]

        usage_key = (bucket_id, today)
        current = self._usage.get(usage_key, 0)
        if current >= limit:
            raise HTTPException(
                status_code=429,
                detail="Rate limit exceeded",
                headers={
                    "Retry-After": str(retry_after),
                    "X-RateLimit-Limit": str(limit),
                    "X-RateLimit-Remaining": "0",
                },
            )

        new_count = current + 1
        self._usage[usage_key] = new_count
        remaining = max(0, limit - new_count)
        if response is not None:
            response.headers["X-RateLimit-Limit"] = str(limit)
            response.headers["X-RateLimit-Remaining"] = str(remaining)

    def _derive_showcase_ip(self, request: Request) -> str:
        # Trust only the proxy-injected X-Showcase-Client-IP header (never leftmost X-Forwarded-For).
        showcase_ip = request.headers.get("x-showcase-client-ip", "").strip()
        if showcase_ip:
            return showcase_ip
        return request.client.host if request.client and request.client.host else "unknown"

    def _derive_public_issuance_ip(self, request: Request) -> str:
        if self._trust_proxy:
            xff = request.headers.get("x-forwarded-for", "")
            if xff:
                hops = [hop.strip() for hop in xff.split(",") if hop.strip()]
                if hops:
                    return hops[-1]
        return request.client.host if request.client and request.client.host else "unknown"

    def authenticate_request(
        self, request: Request, response: Response
    ) -> Dict[str, Any]:
        token = _extract_bearer_or_api_key(request)
        if not token:
            raise HTTPException(status_code=401, detail="Invalid or missing API key")

        with self._lock:
            record = self._resolve_key_locked(token)
            if record is None:
                raise HTTPException(
                    status_code=401, detail="Invalid or missing API key"
                )

            tier = record["tier"]
            if tier == "free":
                limit = int(record.get("daily_limit") or self._rate_limit_daily)
                self._consume_rate_limit_locked(f"key:{token}", limit, response)
            elif tier == "showcase":
                client_ip = self._derive_showcase_ip(request)
                self._consume_rate_limit_locked(
                    f"ip:{client_ip}", self._showcase_ip_daily_limit, response
                )
            elif tier == "admin":
                pass
            else:
                limit = int(record.get("daily_limit") or self._rate_limit_daily)
                self._consume_rate_limit_locked(f"key:{token}", limit, response)

            return record

    def authenticate_autocomplete(
        self, request: Request, response: Response
    ) -> Dict[str, Any]:
        token = _extract_bearer_or_api_key(request)
        if not token:
            raise HTTPException(status_code=401, detail="Invalid or missing API key")

        with self._lock:
            record = self._resolve_key_locked(token)
            if record is None:
                raise HTTPException(
                    status_code=401, detail="Invalid or missing API key"
                )

            tier = record["tier"]
            if tier == "admin":
                return record
            if tier == "showcase":
                client_ip = self._derive_showcase_ip(request)
                self._consume_rate_limit_locked(
                    f"ac_ip:{client_ip}", _AUTOCOMPLETE_DAILY_LIMIT, response
                )
            else:
                self._consume_rate_limit_locked(
                    f"ac_key:{token}", _AUTOCOMPLETE_DAILY_LIMIT, response
                )
            return record

    def authenticate_admin(self, request: Request) -> Dict[str, Any]:
        token = _extract_admin_candidate(request)
        if not token:
            raise HTTPException(status_code=401, detail="Invalid or missing API key")

        with self._lock:
            record = self._resolve_key_locked(token)
            if record is None:
                raise HTTPException(
                    status_code=401, detail="Invalid or missing API key"
                )
            if record["tier"] != "admin":
                raise HTTPException(
                    status_code=403, detail="Admin privileges required"
                )
            return record

    def authorize_key_issuance(self, request: Request, response: Response) -> None:
        with self._lock:
            if self._admin_key:
                token = _extract_admin_candidate(request)
                if not token:
                    raise HTTPException(
                        status_code=401, detail="Invalid or missing API key"
                    )
                record = self._resolve_key_locked(token)
                if record is None:
                    raise HTTPException(
                        status_code=401, detail="Invalid or missing API key"
                    )
                if record["tier"] != "admin":
                    raise HTTPException(
                        status_code=403, detail="Admin privileges required"
                    )
                return

            if not self._allow_public_key_issuance:
                raise HTTPException(
                    status_code=403,
                    detail="Key issuance requires FINSEARCH_ADMIN_KEY or FINSEARCH_ALLOW_PUBLIC_KEY_ISSUANCE=true",
                )

            client_ip = self._derive_public_issuance_ip(request)
            self._consume_rate_limit_locked(
                f"key_issue:{client_ip}", _PUBLIC_KEY_ISSUANCE_DAILY_LIMIT, response
            )

    def issue_key(self, label: Optional[str] = None) -> Dict[str, Any]:
        with self._lock:
            api_key = f"fs_{secrets.token_urlsafe(24)}"
            record = {
                "tier": "free",
                "label": label,
                "daily_limit": self._rate_limit_daily,
            }
            self._dynamic_keys[api_key] = record
            self._save_keys_file_locked()
            return {
                "api_key": api_key,
                "label": label,
                "tier": "free",
                "daily_limit": self._rate_limit_daily,
            }


auth_service = AuthService()


def require_api_key(request: Request, response: Response) -> Dict[str, Any]:
    return auth_service.authenticate_request(request, response)


def require_autocomplete_key(request: Request, response: Response) -> Dict[str, Any]:
    return auth_service.authenticate_autocomplete(request, response)


def require_admin_key(request: Request) -> Dict[str, Any]:
    return auth_service.authenticate_admin(request)
