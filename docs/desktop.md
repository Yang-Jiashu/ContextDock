# Desktop controls

[简体中文](desktop.zh-CN.md) · [Personal assistant](personal.md) · [Installation](../packaging/README.md)

Open the verified standalone executable without arguments, select option **3** in the [Quickstart](../packaging/quickstart/README.md#english) or run `contextdock --lang en desktop`. The control window lets you choose devices and start or stop the service. Your browser hosts the assistant.

## Start on this computer

1. Keep **This computer** selected. Leave all AI assistants unchecked to try to-dos and memory. Opening the window alone starts no service.
2. Select **Start and open assistant**. Keep the window and browser tab open. If the browser fails to start, open the displayed address on this computer and use **Show codes**. The one-use link expires after ten minutes.
3. To add models, stop the service and select one or more assistants. Codex CLI and Claude Code require installed, signed-in commands on your PATH. For [Ollama](ollama.md), start the local service and set `CONTEXTDOCK_OLLAMA_MODEL` to an installed model before launching the desktop window. Review what you send. Provider charges may apply.

This uses the personal space, normally in `~/.contextdock/personal`. For a shared project use the [project dashboard](remote.md).

## Use cellular data and test notifications

1. Install [Tailscale](https://tailscale.com/download) on each device, join the same private network and enable MagicDNS and HTTPS certificates in [DNS settings](https://login.tailscale.com/admin/dns). The computer's DNS name appears in public certificate logs. Keep Tailscale Serve port 8443 available on this computer.
2. Select **Computer and phones** and **Start phone access**. Scan the QR or open the private HTTPS address. The QR contains only the address. On iPhone with iOS 16.4 or newer, open it in Safari, use **Share → Add to Home Screen**, then launch from that icon **before pairing**. On Android use Chrome.
3. Select **Show codes**. Within ten minutes, enter one unused ten-digit code per device, including leading zeros. There are three codes, enough for a computer and two phones. Keep screenshots private. All paired devices can read and edit the space and use connected assistants.
4. In the web page settings choose **Enable alerts**, grant permission and select **Send test** on each phone. Turn off Wi-Fi and refresh over cellular while Tailscale stays connected. Verify that a test alert arrives. The computer must remain awake and online with the control window running.

**Stop** or closing the window ends access and interrupts work in progress. Sessions last up to 24 hours. If no device pairs, the service stops after ten minutes. Restart for new codes, pair again and re-enable alerts. For different limits or an existing private proxy, use the [command line](personal.md).

## If the window doesn't open

For Python installs, check `python -m tkinter` on a graphical desktop. Use Python with Tk support, often `python3-tk` on Linux. For Chinese on Linux install a CJK font and use a Tk build with font support. The controls fall back to English if Chinese fonts are unavailable. Use `contextdock personal` to work without Tk.
