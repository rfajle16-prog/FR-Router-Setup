import socket
import requests


def get_local_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return None


def detect_gateway(timeout=3.0):
    local_ip = get_local_ip()
    candidates = []
    if local_ip and "." in local_ip:
        prefix = ".".join(local_ip.split(".")[:3])
        candidates.extend([f"{prefix}.1", f"{prefix}.254"])
    for fallback in ("192.168.0.1", "192.168.1.1", "192.168.10.1"):
        if fallback not in candidates:
            candidates.append(fallback)

    headers = {"User-Agent": "Mozilla/5.0"}
    for ip in candidates:
        url = f"http://{ip}/"
        try:
            r = requests.get(url, headers=headers, timeout=timeout)
            if r.status_code < 500:
                r.encoding = r.apparent_encoding or "utf-8"
                return ip, url, r.text, dict(r.headers)
        except Exception:
            continue
    return None, None, "", {}
