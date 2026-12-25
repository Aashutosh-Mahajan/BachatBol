import os
from ipaddress import IPv6Address, ip_address, ip_network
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


def quota_address(value):
    address = ip_address(value.split("%")[0])
    if isinstance(address, IPv6Address):
        if address.ipv4_mapped:
            return str(address.ipv4_mapped)
        return str(ip_network((address, 64), strict=False))
    return str(address)


def visitor(request):
    if os.getenv("DIRECT_CLOUD_RUN") == "1" and os.getenv("K_SERVICE"):
        # Only direct ingress, never an external load balancer or Vercel rewrite.
        fields = request.headers.getlist("x-forwarded-for")
        if fields:
            try:
                return quota_address(fields[-1].rsplit(",", 1)[-1].strip())
            except ValueError:
                pass
        return "unknown"
    if not request.client:
        return "unknown"
    try:
        return quota_address(request.client.host)
    except ValueError:
        return request.client.host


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
        access_log=False,
    )
