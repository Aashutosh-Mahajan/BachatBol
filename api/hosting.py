import os
from ipaddress import ip_address
from urllib.parse import urlsplit


def origins():
    values = [
        v.strip() for v in os.getenv("ALLOWED_ORIGINS", "").split(",") if v.strip()
    ]
    for value in values:
        parsed = urlsplit(value)
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.hostname
            or "*" in value
            or "@" in value
            or value != f"{parsed.scheme}://{parsed.netloc}"
            or any(c.isspace() for c in value)
        ):
            raise ValueError("ALLOWED_ORIGINS requires exact HTTP(S) origins")
    return values


def visitor(request):
    if os.getenv("DIRECT_CLOUD_RUN") == "1" and os.getenv("K_SERVICE"):
        # Only direct ingress, never an external load balancer or Vercel rewrite.
        fields = request.headers.getlist("x-forwarded-for")
        if fields:
            try:
                return str(
                    ip_address(fields[-1].rsplit(",", 1)[-1].strip().split("%")[0])
                )
            except ValueError:
                pass
        return "unknown"
    return request.client.host if request.client else "unknown"


def port():
    value = int(os.getenv("PORT", "8000"))
    if not 1 <= value <= 65535:
        raise ValueError("Invalid PORT")
    return value


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "api.main:create_app",
        factory=True,
        host="0.0.0.0",
        port=port(),
        proxy_headers=False,
    )
