# Check remote dispatch and lock-screen notifications on two phones

[简体中文](phone-field.zh-CN.md) · [Pairing and troubleshooting](remote.md) · [Signing](signing.md)

The project board uses Web Push through the iPhone Home Screen web app and Android Chrome. Native personal reminders are separate. You can run this check without installing an APK or IPA.

1. Keep the computer awake. Connect all three devices to the same trusted Tailscale network with MagicDNS, HTTPS and Serve enabled. Reserve port 8443. A certificate exposes the hostname in public transparency logs. Use a dedicated host to avoid replacing an existing subscription. Keep public forwarding off.
2. Turn off Wi-Fi in Settings on both phones. Check cellular data, Tailscale and lock-screen notification permissions. Check Focus, notification summaries and battery restrictions. Android needs Chrome with working push services.
3. In the checkout containing this script, run the following with [uv](https://docs.astral.sh/uv/) and Python 3.11+. Alternatively install this checkout with `python -m pip install .` in a fresh virtual environment and omit `uv run`. A previously installed 2.4.0 wheel lacks the field hooks.

```sh
uv run python examples/phone_field.py --report phone-field.json
```

Use a new report name. Keep the terminal private, including the codes and URL. The session runs for up to one hour in a temporary project with two fixed arithmetic workers, without model accounts or access to existing project records.

4. On iOS 16.4+, open the address in Safari, add to Home Screen and launch the installed web app before pairing. Use Chrome on Android. Pair with separate codes within ten minutes. Enable completion notifications and test on each device.
5. On iPhone preview and dispatch #1 to field-a. Lock both screens immediately. Each worker waits about 35 seconds. Observe both lock screens before tapping each notification, then verify the result on each device. Repeat with #2 from Android. Keep Wi-Fi off throughout.
6. Stop with Ctrl+C to write the report and remove the temporary project. Record the actual device evidence separately.

| Dispatcher | Expected result | Cellular dispatch | iPhone lock screen and tap | Android lock screen and tap |
| --- | --- | --- | --- | --- |
| iPhone | #1 · A · 14 + 27 = 41 | Pending | Pending | Pending |
| Android | #2 · B · 92 - 35 = 57 | Pending | Pending | Pending |

The script checks two distinct dispatch sessions, correct worker results and acceptance by Apple Web Push and Google FCM for each task. A null task identifies a test push. The report excludes device identifiers, addresses, keys and pairing codes. A successful exit still requires human confirmation of the device, network, lock screen and opened result. A provider can accept a request without a visible notification. For `gone`, enable notifications again. For `retry`, check connectivity to the push service. For `sent` with no notification, check device permissions and network conditions.
