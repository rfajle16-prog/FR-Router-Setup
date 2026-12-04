from adapters.tplink_agile import TPLinkAgileAdapter


class TpLinkTlWr841nAdapter(TPLinkAgileAdapter):
    name = "TP-Link TL-WR841N (Auto-Generated)"
    manifest_id = "tp_link_tl_wr841n"

    @classmethod
    def can_handle(cls, html, headers):
        low = (html or "").lower()
        return "tl-wr841n" in low
