# Desktop controls for Dori

[简体中文](desktop.zh-CN.md) · [Personal assistant](personal.md) · [Installation](../packaging/README.md)

Open the verified standalone executable without arguments, select option **3** in the [Quickstart](../packaging/quickstart/README.md#english) or run `contextdock --lang en desktop`. In the ContextDock window you can choose devices and models, then start or stop the service. Dori, your personal assistant, opens in a browser.

## Start on this computer

1. Keep **This computer** selected. You can skip model selection to try to-dos, reminders and memory. Opening the window alone starts no service.
2. Select **Start and open assistant**. Keep the window and browser tab open. If the browser fails to start, open the displayed address on this computer and use **Show codes**. The one-use link expires after ten minutes.
3. Try “Remind me tomorrow at 3 pm to call Sam” and confirm the draft. Stop the service before changing models or devices.

## Check setup and choose assistants

Before starting the service, select **Choose models** next to **AI assistants**. Check one or more installed assistants. **Hide models** collapses the choices and shows your selections. In the web app, you can choose a worker for each message.

Select **Check setup** to look for local commands and query the local Ollama model list. This does not sign you in, download anything or run the commands. Choose **Setup guide** for a component to open its official documentation in your browser. Restart the window after changing your PATH.

- Select Codex, Claude or both after installing and signing in to their CLIs. Review what you send. Provider charges may apply.
- For [Ollama](ollama.md), start the local service and check **Ollama**. Choose an installed chat model under **Local model** or enter its name. Use **Refresh** after installing a model. A valid `CONTEXTDOCK_OLLAMA_MODEL` prefills the field. No environment variable is required.
- Tesseract OCR is optional for reading images. Tailscale enables private phone access.

This opens your personal space, normally in `~/.contextdock/personal`. In the browser, use [**Pick up**](personal.md#pick-up-work-in-your-browser) on **Today** or **Chats** to draft a follow-up. Unsent drafts stay in the current tab and disappear on reload or disconnect. For a shared project use the [project dashboard](remote.md).

## Use cellular data and test notifications

1. Install [Tailscale](https://tailscale.com/download) on each device, join the same private network and enable MagicDNS and HTTPS certificates in [DNS settings](https://login.tailscale.com/admin/dns). The computer's DNS name appears in public certificate logs. Keep Tailscale Serve port 8443 available on this computer.
2. Select **Computer and phones**, choose **Devices** (1–5) and **Hours** (1–168). If you want model replies, open **Choose models** and select your assistants. Then select **Start phone access**. Count every browser or app you intend to pair. Scan the QR or open the private HTTPS address. The QR contains only the address. On iPhone with iOS 16.4 or newer, open it in Safari, use **Share → Add to Home Screen**, then launch from that icon **before pairing**. On Android use Chrome.
3. Select **Show codes**. Within ten minutes, enter one unused ten-digit code per device, including leading zeros. By default there are three codes, enough for a computer and two phones. Keep screenshots private. All paired devices can read and edit the space and use connected assistants.
4. In the web page settings choose **Enable alerts**, grant permission and select **Send test** on each phone. Turn off Wi-Fi and refresh over cellular while Tailscale stays connected. Verify that a test alert arrives. The computer must remain awake and online with the control window running.

**Stop** or closing the window ends access and interrupts work in progress. Sessions default to 24 hours. If no device pairs, the service stops after ten minutes. Restart for new codes, pair again and re-enable alerts. For an existing private proxy, use the [command line](personal.md).

## If the window doesn't open

For Python installs, check `python -m tkinter` on a graphical desktop. Use Python with Tk support, often `python3-tk` on Linux. For Chinese on Linux install a CJK font and use a Tk build with font support. The controls fall back to English if Chinese fonts are unavailable. Use `contextdock personal` to work without Tk.
