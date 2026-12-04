from pathlib import Path
from pythonforandroid.toolchain import ToolchainCL


def after_apk_build(toolchain: ToolchainCL):
    manifest_file = Path(toolchain._dist.dist_dir) / "src" / "main" / "AndroidManifest.xml"
    if not manifest_file.exists():
        print("p4a hook: AndroidManifest.xml not found at", manifest_file)
        return
    old_manifest = manifest_file.read_text(encoding="utf-8")
    if "usesCleartextTraffic" not in old_manifest:
        new_manifest = old_manifest.replace(
            "<application",
            '<application android:usesCleartextTraffic="true"',
            1,
        )
        manifest_file.write_text(new_manifest, encoding="utf-8")
        print("p4a hook: Injected android:usesCleartextTraffic=true")
