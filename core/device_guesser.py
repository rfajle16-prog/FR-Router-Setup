def is_random_mac(mac):
    if not mac or len(mac) < 2:
        return False
    clean = mac.replace(":", "").replace("-", "").upper()
    return len(clean) >= 2 and clean[1] in ("2", "6", "A", "E")


def guess_device_info(hostname, mac):
    name = (hostname or "").strip()
    low = name.lower()
    rand_mac = is_random_mac(mac)

    cctv_kw = ("xvr", "dvr", "nvr", "ipc", "cam", "hikvision", "dahua", "ezviz", "imou")
    tv_kw = ("tv", "bravia", "tizen", "webos", "androidtv", "mi-box", "firetv", "roku", "chromecast")
    pc_kw = ("desktop", "laptop", "macbook", "imac", "thinkpad", "ubuntu", "windows", "-pc")
    printer_kw = ("printer", "epson", "canon", "brother", "hp-")
    phone_kw = (
        "iphone", "ipad", "android", "galaxy", "samsung", "redmi", "xiaomi",
        "poco", "realme", "oppo", "vivo", "oneplus", "infinix", "tecno",
        "itel", "symphony", "walton", "pixel", "huawei", "honor", "hot-", "tab"
    )

    if any(k in low for k in cctv_kw):
        dtype = "CCTV / DVR"
    elif any(k in low for k in tv_kw):
        dtype = "Smart TV"
    elif any(k in low for k in pc_kw):
        dtype = "PC / Laptop"
    elif any(k in low for k in printer_kw):
        dtype = "Printer"
    elif any(k in low for k in phone_kw) or (low and "-a" in low):
        dtype = "Phone / Tablet"
    elif not name or low == "unknown":
        dtype = "Phone (Private MAC)" if rand_mac else "Unknown Device"
    else:
        dtype = "Phone (Private MAC)" if rand_mac else "Network Device"

    display = name if name and low != "unknown" else f"Unknown ({dtype})"
    return {
        "display_name": display,
        "device_type": dtype,
        "is_random_mac": rand_mac,
    }
