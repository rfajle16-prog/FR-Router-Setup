import os
import sys
import webbrowser

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

import web_server


def is_compiled_apk():
    return ("iiec.pyramide" not in sys.executable) and ("ANDROID_ARGUMENT" in os.environ)


def run_apk_webview():
    from kivy.app import App
    from kivy.clock import Clock
    from kivy.uix.widget import Widget
    from jnius import autoclass
    from android.runnable import run_on_ui_thread

    srv, port = web_server.start_server(0)
    url = f"http://127.0.0.1:{port}/"

    WebView = autoclass("android.webkit.WebView")
    WebViewClient = autoclass("android.webkit.WebViewClient")
    activity = autoclass("org.kivy.android.PythonActivity").mActivity

    @run_on_ui_thread
    def mount_webview(*_args):
        wv = WebView(activity)
        settings = wv.getSettings()
        settings.setJavaScriptEnabled(True)
        settings.setDomStorageEnabled(True)
        wv.setWebViewClient(WebViewClient())
        activity.setContentView(wv)
        wv.loadUrl(url)

    class WebRoot(Widget):
        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            Clock.schedule_once(mount_webview, 0.2)

    class FRRouterAPKApp(App):
        title = "FR Router Setup"

        def build(self):
            return WebRoot()

        def on_stop(self):
            web_server.CONTROLLER.logout()
            try:
                srv.shutdown()
            except Exception:
                pass

    FRRouterAPKApp().run()


def run_pydroid_browser():
    srv, port = web_server.start_server(8765)
    url = f"http://127.0.0.1:{port}/"
    print(f"FR Router Setup running at: {url}")
    print("Press ENTER (or Ctrl+C) to stop server cleanly...")
    webbrowser.open(url)
    try:
        input()
    except (KeyboardInterrupt, EOFError):
        pass
    finally:
        web_server.CONTROLLER.logout()
        srv.shutdown()
        srv.server_close()
        print("Stopped cleanly.")


if __name__ == "__main__":
    if is_compiled_apk():
        run_apk_webview()
    else:
        run_pydroid_browser()
