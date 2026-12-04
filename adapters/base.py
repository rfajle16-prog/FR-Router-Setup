class RouterAdapter:
    name = "BaseAdapter"

    def __init__(self, base_url, initial_html=""):
        self.base_url = base_url if base_url.endswith("/") else base_url + "/"
        self.initial_html = initial_html

    @classmethod
    def can_handle(cls, html, headers):
        return False

    def login_prompt_mode(self, html):
        return "user_pass"

    def login(self, username, password):
        raise NotImplementedError

    def smart_login(self, manual_prompt_fn=None):
        mode = self.login_prompt_mode(self.initial_html)
        if mode == "pass_only":
            defaults = [("", "admin"), ("", "admin1"), ("", "admin123")]
        else:
            defaults = [("admin", "admin")]

        for u, p in defaults:
            if self.login(u, p):
                return True, "auto"

        if manual_prompt_fn:
            u, p = manual_prompt_fn(mode)
            if self.login(u, p):
                return True, "manual"
        return False, "failed"

    def get_saved_view(self):
        raise NotImplementedError

    def setup_pppoe(self, pppoe_user, pppoe_pass, ssid_24, wifi_pass_24,
                    ssid_5g=None, wifi_pass_5g=None, apply_rules=True):
        raise NotImplementedError

    def setup_dynamic_ip(self, ssid_24, wifi_pass_24,
                         ssid_5g=None, wifi_pass_5g=None, apply_rules=True):
        raise NotImplementedError

    def apply_backend_rules(self, toggle_firewall=True, enable_remote=True,
                            forbid_wan_ping=None, timezone="+06:00"):
        raise NotImplementedError

    def get_clients(self):
        raise NotImplementedError

    def block_client(self, mac):
        raise NotImplementedError

    def unblock_client(self, mac):
        raise NotImplementedError

    def reboot(self):
        raise NotImplementedError

    def factory_reset(self):
        raise NotImplementedError

    def logout(self):
        pass
