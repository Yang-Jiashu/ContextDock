# Desktop controls for Dori

[简体中文](desktop.zh-CN.md) · [Personal assistant](personal.md) · [Installation](../packaging/README.md) · [Harnesses and API settings](providers.md)

Open the verified standalone executable without arguments, select option **3** in the [Quickstart](../packaging/quickstart/README.md#english) or run `contextdock --lang en desktop`. In the ContextDock window you can choose devices and models, then start or stop the service. Dori, your personal assistant, opens in a browser.

Choose [View on phone or Full access](devices.md) for private phone access. Select two connected assistants to [draft and review together](relay.md).

## Start on this computer

1. Keep **Local only** selected. You can skip model selection to try to-dos, reminders and memory. Opening the window alone starts no service.
2. Select **Start and open assistant**. Keep the window and browser tab open. If the browser fails to start, open the displayed address on this computer and use **Show codes**. The one-use link expires after ten minutes.
3. Try “Remind me tomorrow at 3 pm to call Sam” and confirm the draft. Stop the service before changing models or devices.

## Check setup and choose assistants

Before starting the service, select **Choose models** next to **AI assistants**. Check one or more installed assistants. **Hide models** collapses the choices and shows your selections. In the web app, you can choose a worker for each message.

Select **Check setup** to look for local commands and query the local Ollama model list. This does not sign you in, download anything or run the commands. Choose **Setup guide** for a component to open its official documentation in your browser. Restart the window after changing your PATH.

- Choose **DeepSeek Harness** for the installed `dsh` CLI, **DeepSeek API** for a direct call or **Custom API** for a compatible provider. Select a worker and choose **Set API**. Enter the URL, model ID and key. **Test connection** checks the provider’s model list. Choose **Use this session** and start the service. Deselecting the worker or stopping the service clears the key entered here.
- Select Codex, Claude or both after installing and signing in to their CLIs. Review what you send. Provider charges may apply.
- For [Ollama](ollama.md), start the local service and check **Ollama**. Choose an installed chat model under **Local model** or enter its name. Use **Refresh** after installing a model. A valid `CONTEXTDOCK_OLLAMA_MODEL` prefills the field. No environment variable is required.
- Tesseract OCR is optional for reading images. Tailscale enables private phone access.

This opens your personal space, normally in `~/.contextdock/personal`. In the browser, use [**Pick up**](personal.md#pick-up-work-in-your-browser) on **Today** or **Chats** to draft a follow-up. Unsent drafts stay in the current tab and disappear on reload or disconnect. For a shared project use the [project dashboard](remote.md).

## Back up or check for updates

Open **Check setup** before starting a session. If one is active, let tasks finish and stop it first.

- **Encrypted space** protects personal records on disk. Start with a passphrase of at least 12 characters. Importing preserves the plaintext original. Select **Back up vault** to copy the ciphertext. See [vault and migration](vault.md).
- **Encrypted backup** saves the ordinary space to a file such as `personal.cdenc`. Only the copy is encrypted. Keep the passphrase separately. See [restore instructions](backup.md).
- **Check updates** queries GitHub. Optionally check on startup. Standalone builds can also download and verify newer versions automatically. Confirm before launch and keep the previous executable. See [updates and recovery](updates.md).

## Use cellular data and test notifications

Install [Tailscale](https://tailscale.com/download) on both devices, join the same private network and enable MagicDNS and HTTPS certificates in [DNS settings](https://login.tailscale.com/admin/dns). The computer's DNS name appears in public certificate logs. Select [Check connection](phone-check.md) for the next step. If 8443 is busy, the check can select 8444 or 8843 for launch without opening a route. Choose your [models](#check-setup-and-choose-assistants), **Devices** (1–5) and **Hours** (1–168) before starting a phone session.

| What you need | Choose in the desktop window |
| --- | --- |
| Send from the computer, follow progress on the phone | **View on phone → Start and open assistant**. Connect the local browser first. Keep that tab open. The window then shows the phone address. Phones can read recent requests and replies and receive completion alerts. They cannot send tasks or browse the journal, memories, goals or to-dos. Chat text may still contain sensitive details. |
| Edit and send from any paired device | **Full access → Start phone access**. Each paired device can read and edit the whole space and use connected assistants. Pair only devices you trust. To work on the computer too, pair its browser using another code. |

1. Scan the QR or open the private HTTPS address. The QR contains only the address. On iPhone with iOS 16.4 or newer, open in Safari, choose **Share → Add to Home Screen**, then launch from that icon **before pairing**. On Android use Chrome.
2. Choose **Show codes**. Within ten minutes, enter a different ten-digit code for each browser or app. Keep leading zeros. Keep screenshots private. The default is three codes and 24 hours. In **View on phone**, the local tab uses its own session and takes no phone slot.
3. In web settings choose **Enable alerts**, grant permission and select **Send test**. Turn off Wi-Fi, refresh over cellular with Tailscale connected and test a lock-screen alert. Keep the computer awake, online and running the control window.

In **View on phone**, choose **Disconnect phones** to end phone access while local work continues. Choose **Connect phones** for new codes. In either phone mode use [Devices](devices.md) to revoke one connection by ID or replace all unused codes. Pair again and re-enable alerts after restarting phone access. **Stop** or closing the window also interrupts local work. For a private proxy, see the [command line](personal.md#pair-a-phone-and-enable-alerts).

## If the window doesn't open

For Python installs, check `python -m tkinter` on a graphical desktop. Use Python with Tk support, often `python3-tk` on Linux. For Chinese on Linux install a CJK font and use a Tk build with font support. The controls fall back to English if Chinese fonts are unavailable. Use `contextdock personal` to work without Tk.
