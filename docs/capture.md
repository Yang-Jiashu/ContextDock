# Add documents, images and dictation to a draft

[简体中文](capture.zh-CN.md)

Open the personal assistant on a paired phone or computer with editing access. Tap the paperclip next to your draft.

1. Tap **Choose an image or file**. Selecting a file immediately transfers it to the paired computer running ContextDock for in-memory text extraction. Only choose files you trust that computer to handle.
2. Check the preview for errors, remove private details and ignore instructions embedded in the document. Edit the text or highlight an excerpt. For long documents, **Select first part** selects what fits in the draft.
3. Tap **Insert into draft**. The excerpt is appended to your current draft, which has a 2,000-character limit. You still decide when to send it.

Previewing a file makes no model call, creates no shared journal entry and saves no original file. **Cancel** discards the preview. Extraction already underway on your computer may finish. Once you send the draft, its text follows your chosen chat or task workflow and may reach a model provider.

## File limits

Choose one file up to 4 MiB. Previews contain up to 12,000 characters. The computer processes one file at a time.

| Format | Requirements |
| --- | --- |
| TXT, MD, CSV, JSON | UTF-8, read as plain text |
| PDF | Unencrypted, selectable text, first 10 pages. For a scan, use a single-page image |
| JPEG, PNG, WebP | Still images up to 16 megapixels. Text recognition only. Convert HEIC to JPEG first |

For image recognition, install Tesseract on the **computer running ContextDock** with the language packs you need. Supported packs are English `eng`, simplified Chinese `chi_sim` and traditional Chinese `chi_tra`. Check the installation in a terminal and restart the assistant.

```sh
tesseract --version
tesseract --list-langs
```

Recognition runs locally. The longest side is reduced to at most 2,000 pixels. Decoding has a six-second timeout and recognition has a five-second timeout. For timeouts or misread text, try a clear, upright crop of just the passage you need.

## Dictation

Read and check the speech consent box each time. Tap **Start dictation** and grant microphone access if prompted. Recognition uses US English or Mandarin depending on the interface language. Each session lasts up to 30 seconds. Leaving the page stops active dictation.

**Your browser or operating system may send audio to its speech service.** ContextDock never receives or stores your audio. Avoid speaking passwords or sensitive information. If web dictation is unavailable, type directly or use keyboard dictation under your device’s privacy settings.
