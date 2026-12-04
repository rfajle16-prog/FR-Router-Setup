import json
import os
import re
import requests


CUSTOM_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "adapters", "custom")


def _slugify(text):
    slug = re.sub(r"[^a-zA-Z0-9]+", "_", (text or "router").lower()).strip("_")
    return slug or "custom_router"


def inspect_router_signature(base_url, html, headers):
    low = (html or "").lower()
    title_m = re.search(r"<title>(.*?)</title>", html or "", re.I | re.S)
    title = title_m.group(1).strip() if title_m else ""

    model_m = re.search(r'modelName\s*=\s*["\']([^"\']+)["\']', html or "")
    model_hint = model_m.group(1).strip() if model_m else title

    # Detect brand with word-safe patterns
    brand = "Generic"
    for b, patterns in [
        ("TP-Link", (r"tp-link", r"tplinklogin", r"tplinkwifi", r"pcsubwin")),
        ("Tenda", (r"\btenda\b", r"goform/getstatus", r"goform/login")),
        ("Mercusys", (r"mercusys", r"mwlogin")),
        ("Netis", (r"\bnetis\b", r"\bnetcore\b")),
        ("D-Link", (r"d-link", r"\bdlink\b")),
        ("ASUS", (r"\basus\b", r"main_login\.asp")),
        ("Xiaomi", (r"\bxiaomi\b", r"\bmiwifi\b")),
        ("Huawei", (r"\bhuawei\b", r"\bhg8\d+", r"\beg8\d+")),
        ("MikroTik", (r"mikrotik", r"routeros", r"webfig")),
    ]:
        if any(re.search(p, low) for p in patterns):
            brand = b
            break

    # Detect login mode & auth type
    has_user_input = bool(re.search(r'id=["\']?userName["\']?|name=["\']?(?:user|username|usr)["\']?', html or "", re.I))
    login_mode = "user_pass" if has_user_input else "pass_only"

    if "pcsubwin" in low and "base64encoding" in low:
        auth_type = "cookie_basic_base64"
        protocol = "tplink_agile_cgi"
    elif "userRpm" in (html or "") or "tplinklogin" in low:
        auth_type = "cookie_basic_base64"
        protocol = "tplink_userrpm_or_agile"
    elif "goform/" in low:
        auth_type = "form_post"
        protocol = "tenda_goform"
    elif "<form" in low:
        auth_type = "form_post"
        protocol = "generic_form_http"
    else:
        auth_type = "http_basic_or_js"
        protocol = "generic_http"

    form_action_m = re.search(r'<form[^>]+action=["\']?([^"\'\s>]+)', html or "", re.I)
    form_action = form_action_m.group(1) if form_action_m else ""
    inputs = re.findall(r'<input[^>]+(?:id|name)=["\']?([^"\'\s>]+)', html or "", re.I)

    return {
        "brand": brand,
        "model_hint": model_hint or brand,
        "title": title,
        "base_url": base_url,
        "login_mode": login_mode,
        "auth_type": auth_type,
        "protocol": protocol,
        "form_action": form_action,
        "input_fields": list(dict.fromkeys(inputs))[:12],
        "server_header": headers.get("Server", ""),
    }


def detect_features_with_adapter(adapter):
    features = {
        "gateway_detect": True,
        "smart_login": True,
        "pppoe_setup": False,
        "dynamic_ip_setup": False,
        "dual_band_5g": False,
        "firewall_toggle": False,
        "remote_management": False,
        "wan_ping": False,
        "timezone_dhaka": False,
        "client_manager": False,
        "block_unblock": False,
        "reboot": False,
        "factory_reset": False,
    }
    try:
        view = adapter.get_saved_view()
        clients = adapter.get_clients()
        features.update({
            "pppoe_setup": True,
            "dynamic_ip_setup": True,
            "dual_band_5g": bool(view.get("dual_band")),
            "firewall_toggle": "firewall_enabled" in view,
            "remote_management": "remote_mgmt_enabled" in view,
            "wan_ping": "wan_ping_blocked" in view,
            "timezone_dhaka": "timezone" in view,
            "client_manager": isinstance(clients, list),
            "block_unblock": hasattr(adapter, "block_client"),
            "reboot": hasattr(adapter, "reboot"),
            "factory_reset": hasattr(adapter, "factory_reset"),
        })
    except Exception:
        pass
    return features


def generate_custom_adapter(signature, features=None, save_dir=CUSTOM_DIR):
    os.makedirs(save_dir, exist_ok=True)
    slug = _slugify(f"{signature['brand']}_{signature['model_hint']}")
    class_name = "".join(w.capitalize() for w in slug.split("_")) + "Adapter"

    manifest = {
        "id": slug,
        "class_name": class_name,
        "signature": signature,
        "features": features or {},
    }
    json_path = os.path.join(save_dir, f"{slug}.json")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)

    base_cls = "TPLinkAgileAdapter" if signature["protocol"] == "tplink_agile_cgi" else "RouterAdapter"
    base_import = (
        "from adapters.tplink_agile import TPLinkAgileAdapter"
        if base_cls == "TPLinkAgileAdapter"
        else "from adapters.base import RouterAdapter"
    )
    keyword = (signature.get("model_hint") or signature.get("brand") or "router").lower()

    py_code = f'''{base_import}


class {class_name}({base_cls}):
    name = "{signature['brand']} {signature['model_hint']} (Auto-Generated)"
    manifest_id = "{slug}"

    @classmethod
    def can_handle(cls, html, headers):
        low = (html or "").lower()
        return "{keyword}" in low
'''
    py_path = os.path.join(save_dir, f"{slug}_adapter.py")
    with open(py_path, "w", encoding="utf-8") as f:
        f.write(py_code)

    return manifest, json_path, py_path
