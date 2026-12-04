[app]
title = FR Router Setup
package.name = frroutersetup
package.domain = org.frrouter
source.dir = .
source.include_exts = py,png,jpg,kv,html,css,js,json
version = 1.0.0

requirements = python3,kivy,pyjnius,requests,urllib3,charset-normalizer,idna,certifi
icon.filename = %(source.dir)s/assets/FR_Router_Setup.png
presplash.filename = %(source.dir)s/assets/FR_Router_Setup.png

orientation = portrait
fullscreen = 0

android.permissions = INTERNET,ACCESS_NETWORK_STATE,ACCESS_WIFI_STATE
android.api = 33
android.minapi = 21
android.ndk = 25b
android.accept_sdk_license = True
android.archs = arm64-v8a,armeabi-v7a
p4a.hook = p4a/hook.py

[buildozer]
log_level = 2
warn_on_root = 1
