import base64
import re
import requests
from adapters.base import RouterAdapter
from core.device_guesser import guess_device_info

ACT_GET = 1
ACT_SET = 2
ACT_ADD = 3
ACT_DEL = 4
ACT_GL = 5
ACT_GS = 6
ACT_OP = 7
ACT_CGI = 8


class TPLinkAgileAdapter(RouterAdapter):
    name = "TP-Link Agile/OID Adapter"

    def __init__(self, base_url, initial_html=""):
        super().__init__(base_url, initial_html)
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": "Mozilla/5.0",
            "Referer": self.base_url,
            "Content-Type": "text/plain",
        })
        self._logged_in = False

    @classmethod
    def can_handle(cls, html, headers):
        low = (html or "").lower()
        return "pcsubwin" in low and "base64encoding" in low

    def login_prompt_mode(self, html):
        has_user = bool(re.search(r'id=["\']?userName["\']?', html or "", re.I))
        return "user_pass" if has_user else "pass_only"

    def _check_lock_status(self, html):
        if re.search(r"forbidAdminLogin\s*=\s*1", html):
            raise RuntimeError("Router reports another admin is already logged in.")
        m = re.search(r"authTimes\s*=\s*(\d+)", html)
        if m and int(m.group(1)) >= 8:
            raise RuntimeError(f"Too many failed attempts ({m.group(1)}/10). Stopping to avoid 2-hour lockout.")

    def login(self, username, password):
        r0 = self.session.get(self.base_url, timeout=5)
        r0.encoding = r0.apparent_encoding or "utf-8"
        self._check_lock_status(r0.text)

        user = username or "admin"
        token = base64.b64encode(f"{user}:{password}".encode("utf-8")).decode("ascii")
        self.session.headers["Cookie"] = f"Authorization=Basic {token}"

        r = self.session.get(self.base_url, timeout=5)
        r.encoding = r.apparent_encoding or "utf-8"
        if "PCSubWin" in r.text or "loginBox" in r.text:
            self.session.headers.pop("Cookie", None)
            self._logged_in = False
            return False
        self._logged_in = True
        return True

    def _cgi(self, actions):
        url = self.base_url + "cgi?" + "&".join(str(a[0]) for a in actions)
        lines = []
        for idx, (act_type, oid, stack, pstack, attrs) in enumerate(actions):
            st = stack or "0,0,0,0,0,0"
            pst = pstack or "0,0,0,0,0,0"
            attr_lines = ""
            count = 0
            if attrs:
                if isinstance(attrs, dict):
                    items = [f"{k}={v}" for k, v in attrs.items()]
                else:
                    items = list(attrs)
                attr_lines = "\r\n".join(items) + "\r\n"
                count = len(items)
            lines.append(f"[{oid}#{st}#{pst}]{idx},{count}\r\n{attr_lines}")

        body = "".join(lines).encode("utf-8")
        r = self.session.post(url, data=body, timeout=10)
        r.encoding = r.apparent_encoding or "utf-8"
        return self._parse_cgi_response(r.text, len(actions))

    def _parse_cgi_response(self, text, num_actions):
        results = [[] for _ in range(num_actions)]
        current = None
        err_code = 0
        for raw_line in text.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            if line.startswith("[") and "]" in line:
                end = line.index("]")
                stack = line[1:end]
                idx_str = line[end + 1:]
                idx = int(idx_str) if idx_str.isdigit() else 0
                if stack == "error":
                    err_code = idx
                    continue
                if stack == "cgi":
                    current = None
                    continue
                current = {"__stack": stack}
                if 0 <= idx < num_actions:
                    results[idx].append(current)
            elif current is not None and "=" in line:
                k, v = line.split("=", 1)
                current[k] = v
        if err_code != 0:
            raise RuntimeError(f"Router CGI error code: {err_code}")
        return results

    def _is_dual_band(self, wlan_list):
        try:
            r = self.session.get(self.base_url + "js/oid_str.js", timeout=5)
            if re.search(r"var\s+INCLUDE_LAN_WLAN_DUALBAND\s*=\s*1\b", r.text):
                return True
        except Exception:
            pass
        for w in wlan_list:
            if "5G" in w.get("X_TP_Band", "") and w.get("status", "") != "Disabled":
                return True
        return False

    def _find_wan_connections(self, ip_conns, ppp_conns):
        ppp = next((c for c in ppp_conns if c.get("name") == "ewan_pppoe" or c.get("X_TP_IPv4Enabled") == "1"), None)
        dyn = next((c for c in ip_conns if c.get("name") == "ewan_ipoe_d" or (c.get("addressingType") == "DHCP" and c.get("X_TP_IPv4Enabled") == "1")), None)
        sta = next((c for c in ip_conns if c.get("name") == "ewan_ipoe_s"), None)
        return ppp, dyn, sta

    def get_saved_view(self):
        res = self._cgi([
            (ACT_GET, "IGD_DEV_INFO", None, None, None),
            (ACT_GET, "TIME", None, None, None),
            (ACT_GET, "HTTP_CFG", None, None, None),
            (ACT_GET, "DDOS_CFG", None, None, None),
            (ACT_GL, "WAN_ETH_INTF", None, None, None),
            (ACT_GL, "WAN_IP_CONN", None, None, None),
            (ACT_GL, "WAN_PPP_CONN", None, None, None),
            (ACT_GL, "LAN_WLAN", None, None, None),
        ])
        dev = res[0][0] if res[0] else {}
        tm = res[1][0] if res[1] else {}
        http_cfg = res[2][0] if res[2] else {}
        ddos = res[3][0] if res[3] else {}
        eth_wan = res[4][0] if res[4] else {}
        ip_conns = res[5]
        ppp_conns = res[6]
        wlans = res[7]

        wan_mode = "Unknown"
        pppoe_user = ""
        pppoe_pass = ""
        wan_status = "Disconnected"
        firewall_on = False

        active_ppp = next((c for c in ppp_conns if c.get("enable") == "1" and c.get("X_TP_IPv4Enabled") == "1"), None)
        active_dyn = next((c for c in ip_conns if c.get("enable") == "1" and c.get("X_TP_IPv4Enabled") == "1" and c.get("addressingType") == "DHCP"), None)
        active_sta = next((c for c in ip_conns if c.get("enable") == "1" and c.get("X_TP_IPv4Enabled") == "1" and c.get("addressingType") == "Static" and c.get("name") != "ewan_ipoe_s"), None)

        if active_ppp:
            wan_mode = "PPPoE"
            pppoe_user = active_ppp.get("username", "")
            pppoe_pass = active_ppp.get("password", "")
            wan_status = active_ppp.get("connectionStatus", "")
            firewall_on = active_ppp.get("X_TP_FirewallEnabled") == "1"
        elif active_dyn:
            wan_mode = "Dynamic IP"
            wan_status = active_dyn.get("connectionStatus", "")
            firewall_on = active_dyn.get("X_TP_FirewallEnabled") == "1"
        elif active_sta:
            wan_mode = "Static IP"
            wan_status = active_sta.get("connectionStatus", "")
            firewall_on = active_sta.get("X_TP_FirewallEnabled") == "1"

        dual_band = self._is_dual_band(wlans)
        w24 = next((w for w in wlans if w.get("X_TP_Band") == "2.4GHz"), {})
        w5 = next((w for w in wlans if w.get("X_TP_Band") == "5GHz"), {}) if dual_band else {}

        return {
            "model": dev.get("modelName", "TP-Link"),
            "hardware": dev.get("hardwareVersion", ""),
            "wan_mode": wan_mode,
            "wan_status": wan_status,
            "last_used_intf": eth_wan.get("X_TP_lastUsedIntf", ""),
            "pppoe_username": pppoe_user,
            "pppoe_password": pppoe_pass,
            "pppoe_password_set": bool(pppoe_pass),
            "wifi_24g_ssid": w24.get("SSID", ""),
            "wifi_24g_password": w24.get("X_TP_PreSharedKey", ""),
            "wifi_24g_password_set": bool(w24.get("X_TP_PreSharedKey")),
            "dual_band": dual_band,
            "wifi_5g_ssid": w5.get("SSID", "") if dual_band else "",
            "wifi_5g_password": w5.get("X_TP_PreSharedKey", "") if dual_band else "",
            "firewall_enabled": firewall_on,
            "remote_mgmt_enabled": http_cfg.get("httpRemoteEnabled") == "1",
            "remote_mgmt_port": http_cfg.get("httpRemotePort", "80"),
            "wan_ping_blocked": ddos.get("forbidWanPing") == "1",
            "timezone": tm.get("localTimeZone", ""),
        }

    def apply_backend_rules(self, toggle_firewall=True, enable_remote=True,
                            forbid_wan_ping=None, timezone="+06:00"):
        res = self._cgi([
            (ACT_GET, "HTTP_CFG", None, None, None),
            (ACT_GET, "DDOS_CFG", None, None, None),
            (ACT_GET, "TIME", None, None, None),
            (ACT_GL, "WAN_IP_CONN", None, None, None),
            (ACT_GL, "WAN_PPP_CONN", None, None, None),
        ])
        http_cfg = res[0][0] if res[0] else {}
        ddos = res[1][0] if res[1] else {}
        ip_conns = res[3]
        ppp_conns = res[4]

        actions = []
        if toggle_firewall:
            active_ppp = next((c for c in ppp_conns if c.get("enable") == "1" and c.get("X_TP_IPv4Enabled") == "1"), None)
            active_dyn = next((c for c in ip_conns if c.get("enable") == "1" and c.get("X_TP_IPv4Enabled") == "1" and c.get("addressingType") == "DHCP"), None)
            active_wan = active_ppp or active_dyn
            if active_wan:
                oid = "WAN_PPP_CONN" if active_wan is active_ppp else "WAN_IP_CONN"
                new_fw = "0" if active_wan.get("X_TP_FirewallEnabled") == "1" else "1"
                actions.append((ACT_SET, oid, active_wan["__stack"], None, {"X_TP_FirewallEnabled": new_fw}))

        if enable_remote is not None:
            port = http_cfg.get("httpRemotePort", "80") or "80"
            if enable_remote:
                actions.append((ACT_SET, "HTTP_CFG", None, None, {"httpRemoteEnabled": "1", "httpRemotePort": port}))
                actions.append((ACT_SET, "APP_CFG", None, None, {"remoteHost": ""}))
            else:
                actions.append((ACT_SET, "HTTP_CFG", None, None, {"httpRemoteEnabled": "0"}))

        if forbid_wan_ping is not None:
            actions.append((ACT_SET, "DDOS_CFG", None, None, {
                "forbidLanPing": ddos.get("forbidLanPing", "0"),
                "forbidWanPing": "1" if forbid_wan_ping else "0",
            }))

        if timezone:
            actions.append((ACT_SET, "TIME", None, None, {"localTimeZone": timezone}))

        if actions:
            self._cgi(actions)

    def _update_wlan_band(self, wlan_obj, ssid, wifi_pass):
        if wifi_pass is not None and wifi_pass != "" and len(wifi_pass) < 8:
            raise ValueError("Wi-Fi password must be at least 8 characters.")
        actions = []
        if ssid:
            actions.append((ACT_SET, "LAN_WLAN", wlan_obj["__stack"], None, {
                "SSID": ssid,
                "Standard": wlan_obj.get("standard", "n"),
                "AutoChannelEnable": wlan_obj.get("autoChannelEnable", "1"),
                "Channel": wlan_obj.get("channel", "1"),
                "X_TP_Bandwidth": wlan_obj.get("X_TP_Bandwidth", "Auto"),
                "Enable": "1",
                "SSIDAdvertisementEnabled": wlan_obj.get("SSIDAdvertisementEnabled", "1"),
                "WMMEnable": wlan_obj.get("WMMEnable", "1"),
                "X_TP_FragmentThreshold": wlan_obj.get("X_TP_FragmentThreshold", "2346"),
                "RegulatoryDomain": wlan_obj.get("regulatoryDomain", "DE"),
            }))
        if wifi_pass:
            actions.append((ACT_SET, "LAN_WLAN", wlan_obj["__stack"], None, {
                "BeaconType": "11i",
                "IEEE11iAuthenticationMode": "PSKAuthentication",
                "IEEE11iEncryptionModes": "AESEncryption",
                "X_TP_PreSharedKey": wifi_pass,
                "X_TP_GroupKeyUpdateInterval": "0",
            }))
        if actions:
            self._cgi(actions)

    def setup_pppoe(self, pppoe_user, pppoe_pass, ssid_24, wifi_pass_24,
                    ssid_5g=None, wifi_pass_5g=None, apply_rules=True):
        res = self._cgi([
            (ACT_GL, "WAN_ETH_INTF", None, None, None),
            (ACT_GL, "WAN_IP_CONN", None, None, None),
            (ACT_GL, "WAN_PPP_CONN", None, None, None),
            (ACT_GL, "LAN_WLAN", None, None, None),
        ])
        eth_wan = res[0][0] if res[0] else None
        ip_conns, ppp_conns, wlans = res[1], res[2], res[3]
        ppp, dyn, sta = self._find_wan_connections(ip_conns, ppp_conns)
        if not ppp:
            raise RuntimeError("PPPoE WAN instance not found on router.")

        actions = []
        for c in ip_conns:
            if c.get("X_TP_IPv4Enabled") == "1" and c.get("enable") == "1":
                actions.append((ACT_SET, "WAN_IP_CONN", c["__stack"], None, {"enable": "0"}))
        if eth_wan:
            actions.append((ACT_SET, "WAN_ETH_INTF", eth_wan["__stack"], None, {
                "enable": "1",
                "X_TP_lastUsedIntf": "pppoe_eth3_d",
            }))
        actions.append((ACT_SET, "WAN_PPP_CONN", ppp["__stack"], None, {
            "enable": "1",
            "username": pppoe_user,
            "password": pppoe_pass,
            "connectionTrigger": "AlwaysOn",
            "NATEnabled": "1",
        }))
        self._cgi(actions)

        w24 = next((w for w in wlans if w.get("X_TP_Band") == "2.4GHz"), None)
        if w24:
            self._update_wlan_band(w24, ssid_24, wifi_pass_24)
        if self._is_dual_band(wlans) and (ssid_5g or wifi_pass_5g):
            w5 = next((w for w in wlans if w.get("X_TP_Band") == "5GHz"), None)
            if w5:
                self._update_wlan_band(w5, ssid_5g, wifi_pass_5g)

        if apply_rules:
            self.apply_backend_rules(toggle_firewall=True, enable_remote=True, timezone="+06:00")

    def setup_dynamic_ip(self, ssid_24, wifi_pass_24,
                         ssid_5g=None, wifi_pass_5g=None, apply_rules=True):
        res = self._cgi([
            (ACT_GL, "WAN_ETH_INTF", None, None, None),
            (ACT_GL, "WAN_IP_CONN", None, None, None),
            (ACT_GL, "WAN_PPP_CONN", None, None, None),
            (ACT_GL, "LAN_WLAN", None, None, None),
        ])
        eth_wan = res[0][0] if res[0] else None
        ip_conns, ppp_conns, wlans = res[1], res[2], res[3]
        ppp, dyn, sta = self._find_wan_connections(ip_conns, ppp_conns)
        if not dyn:
            raise RuntimeError("Dynamic IP WAN instance not found on router.")

        actions = []
        for c in ppp_conns:
            if c.get("X_TP_IPv4Enabled") == "1" and c.get("enable") == "1":
                actions.append((ACT_SET, "WAN_PPP_CONN", c["__stack"], None, {
                    "enable": "0",
                    "secondConnection": "sec_conn_disable",
                }))
        for c in ip_conns:
            if c["__stack"] != dyn["__stack"] and c.get("X_TP_IPv4Enabled") == "1" and c.get("enable") == "1":
                actions.append((ACT_SET, "WAN_IP_CONN", c["__stack"], None, {"enable": "0"}))
        if eth_wan:
            actions.append((ACT_SET, "WAN_ETH_INTF", eth_wan["__stack"], None, {
                "enable": "1",
                "X_TP_lastUsedIntf": "ipoe_eth3_d",
            }))
        actions.append((ACT_SET, "WAN_IP_CONN", dyn["__stack"], None, {
            "enable": "1",
            "NATEnabled": "1",
        }))
        self._cgi(actions)

        w24 = next((w for w in wlans if w.get("X_TP_Band") == "2.4GHz"), None)
        if w24:
            self._update_wlan_band(w24, ssid_24, wifi_pass_24)
        if self._is_dual_band(wlans) and (ssid_5g or wifi_pass_5g):
            w5 = next((w for w in wlans if w.get("X_TP_Band") == "5GHz"), None)
            if w5:
                self._update_wlan_band(w5, ssid_5g, wifi_pass_5g)

        if apply_rules:
            self.apply_backend_rules(toggle_firewall=True, enable_remote=True, timezone="+06:00")

    def get_clients(self):
        res = self._cgi([
            (ACT_GL, "LAN_HOST_ENTRY", None, None, None),
            (ACT_GL, "LAN_WLAN", None, None, None),
            (ACT_GL, "LAN_WLAN_MACTABLEENTRY", None, None, None),
            (ACT_GET, "FIREWALL", None, None, None),
            (ACT_GL, "INTERNAL_HOST", None, None, None),
            (ACT_GL, "RULE", None, None, None),
        ])
        hosts, wlans, mac_entries = res[0], res[1], res[2]
        fw = res[3][0] if res[3] else {}
        int_hosts, rules = res[4], res[5]

        blocked_macs = set()
        w24 = next((w for w in wlans if w.get("X_TP_Band") == "2.4GHz"), {})
        if w24.get("MACAddressControlEnabled") == "1" and w24.get("X_TP_MACAddressControlRule") == "deny":
            for m in mac_entries:
                if m.get("Enabled") == "1" and m.get("MACAddress"):
                    blocked_macs.add(m["MACAddress"].upper())

        if fw.get("enable") == "1":
            active_host_refs = {
                r.get("internalHostRef") for r in rules
                if r.get("enable") == "1"
                and (
                    (r.get("isParentCtrl") != "1" and r.get("action") == "1")
                    or (r.get("isParentCtrl") == "1" and r.get("action") == "0")
                )
            }
            for ih in int_hosts:
                if ih.get("entryName") in active_host_refs and ih.get("mac"):
                    blocked_macs.add(ih["mac"].upper())

        clients = []
        for h in hosts:
            mac = (h.get("MACAddress") or "").upper()
            ip = h.get("IPAddress", "")
            hostname = h.get("hostName", "")
            guess = guess_device_info(hostname, mac)
            clients.append({
                "display_name": guess["display_name"],
                "device_type": guess["device_type"],
                "connection": "Wi-Fi" if h.get("X_TP_ConnType") == "1" else "LAN",
                "is_blocked": mac in blocked_macs,
                "_mac": mac,
                "_ip": ip,
            })
        return clients

    def block_client(self, mac):
        mac = mac.strip().upper()
        mac_clean = mac.replace(":", "").replace("-", "")
        entry_name = f"FR_{mac_clean}"
        rule_name = f"FRB_{mac_clean[:10]}"

        res = self._cgi([
            (ACT_GET, "FIREWALL", None, None, None),
            (ACT_GL, "INTERNAL_HOST", None, None, None),
            (ACT_GL, "RULE", None, None, None),
        ])
        fw = res[0][0] if res[0] else {}
        int_hosts, rules = res[1], res[2]

        if fw.get("enable") != "1":
            self._cgi([(ACT_SET, "FIREWALL", None, None, {"enable": "1", "defaultAction": "0"})])

        existing_host = next((ih for ih in int_hosts if ih.get("mac", "").upper() == mac), None)
        if existing_host:
            entry_name = existing_host["entryName"]
        else:
            self._cgi([(ACT_ADD, "INTERNAL_HOST", None, None, {
                "type": "1",
                "entryName": entry_name,
                "mac": mac,
            })])

        existing_rule = next((r for r in rules if r.get("internalHostRef") == entry_name and r.get("isParentCtrl") != "1"), None)
        rule_attrs = {
            "ruleName": rule_name,
            "internalHostRef": entry_name,
            "externalHostRef": "",
            "scheduleRef": "",
            "action": "1",
            "enable": "1",
            "direction": "1",
            "protocol": "3",
        }
        if existing_rule:
            self._cgi([(ACT_SET, "RULE", existing_rule["__stack"], None, rule_attrs)])
        else:
            self._cgi([(ACT_ADD, "RULE", None, None, rule_attrs)])

    def unblock_client(self, mac):
        mac = mac.strip().upper()
        res = self._cgi([
            (ACT_GL, "INTERNAL_HOST", None, None, None),
            (ACT_GL, "RULE", None, None, None),
            (ACT_GL, "LAN_WLAN_MACTABLEENTRY", None, None, None),
        ])
        int_hosts, rules, mac_entries = res[0], res[1], res[2]

        matching_hosts = [ih for ih in int_hosts if ih.get("mac", "").upper() == mac]
        host_names = {ih["entryName"] for ih in matching_hosts}

        del_actions = []
        for r in rules:
            if r.get("internalHostRef") in host_names and r.get("isParentCtrl") != "1":
                del_actions.append((ACT_DEL, "RULE", r["__stack"], None, None))
        if del_actions:
            self._cgi(del_actions)

        host_del = []
        for ih in matching_hosts:
            if ih.get("entryName", "").startswith("FR_"):
                host_del.append((ACT_DEL, "INTERNAL_HOST", ih["__stack"], None, None))
        if host_del:
            self._cgi(host_del)

        wlan_del = []
        for m in mac_entries:
            if m.get("MACAddress", "").upper() == mac:
                wlan_del.append((ACT_DEL, "LAN_WLAN_MACTABLEENTRY", m["__stack"], None, None))
        if wlan_del:
            self._cgi(wlan_del)

    def reboot(self):
        self._cgi([(ACT_OP, "ACT_REBOOT", None, None, None)])

    def factory_reset(self):
        self._cgi([(ACT_OP, "ACT_FACTORY_RESET", None, None, None)])

    def logout(self):
        if self._logged_in:
            try:
                self._cgi([(ACT_CGI, "/cgi/logout", None, None, None)])
            except Exception:
                pass
            self._logged_in = False
