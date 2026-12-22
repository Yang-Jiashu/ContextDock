# Check a native download

[简体中文](signing.zh-CN.md) · [Build and check locally](../packaging/README.md)

Extract the release archive first. The GitHub attestation covers the **executable inside** the archive. SHA-256 sidecars detect changed bytes. A verified attestation ties those bytes to a repository, build workflow and source commit. A Windows or macOS publisher signature separately identifies the developer to the operating system.

## Verify before opening

Use a recent, authenticated [GitHub CLI](https://cli.github.com/) and the full commit SHA of the trusted release tag. In a local clone with the tag fetched, the following example checks Linux. Substitute the path of your extracted executable and the version you downloaded.

```sh
commit=$(git rev-parse 'v3.0.0^{commit}') &&
gh attestation verify ./contextdock-linux-x86_64 \
  --repo Yang-Jiashu/ContextDock \
  --signer-workflow Yang-Jiashu/ContextDock/.github/workflows/ci.yml \
  --source-digest "$commit" --deny-self-hosted-runners
```

Only a successful result establishes verified provenance. If the command fails, check the file and version against the [CI run](https://github.com/Yang-Jiashu/ContextDock/actions/workflows/ci.yml). When GitHub cannot issue an attestation the run records a warning and **No verified provenance**. In that case consider [building from trusted source](../packaging/README.md).

**Windows**  In PowerShell inspect the signer, status and timestamp.

```powershell
Get-AuthenticodeSignature .\contextdock-windows-x86_64.exe |
    Format-List Status,SignerCertificate,TimeStamperCertificate
```

**macOS**  Choose `arm64` or `x86_64` for your Mac.

```sh
codesign --verify --strict --verbose=2 ./contextdock-macos-arm64
codesign --display --verbose=4 ./contextdock-macos-arm64
spctl --assess --type execute --verbose=4 ./contextdock-macos-arm64
```

Look for the expected publisher and a valid timestamp on Windows, or a Developer ID Application identity and Gatekeeper acceptance on macOS. An ad hoc signature provides no publisher identity. Apple cannot staple a ticket to a raw CLI binary, so Gatekeeper may need network access. Keep system security checks enabled.

## Maintainers

Protect `main`, release tags and workflow changes before adding any signing material. Use disposable GitHub-hosted runners. The [CI workflow](../.github/workflows/ci.yml) enables publisher steps only in `Yang-Jiashu/ContextDock` for pushes or manual runs on `main` or numeric `vX.Y.Z` tags whose commit belongs to the history of `main`. Pull requests and forks receive no signing material from those steps.

Configure **Settings → Secrets and variables → Actions** for each platform. Encode binary files as single-line base64 locally. Keep the files and values out of git, issues and chat. Base64 itself offers no protection.

| Actions secret | Value |
| --- | --- |
| `CD_WINDOWS_PFX_B64` | Base64 of a trusted code signing PFX with private key, only if your issuer permits this storage model |
| `CD_WINDOWS_PFX_PASSWORD` | PFX password |
| `CD_MAC_P12_B64` | Base64 of the Developer ID Application certificate and private key exported as PKCS#12 |
| `CD_MAC_P12_PASSWORD` | PKCS#12 password |
| `CD_APPLE_API_KEY_B64` | Base64 of the App Store Connect team API key file (.p8) with notarization access |
| `CD_APPLE_KEY_ID` | Apple API key ID |
| `CD_APPLE_ISSUER_ID` | App Store Connect issuer UUID |

Hardware-backed Windows keys require a separate provider integration. Leave the Windows secrets empty in that case. When a platform has no credentials, the job warns and builds without a publisher signature. Partial credentials, invalid certificates, signing errors and failed notarization stop the build for that platform.

Windows uses SignTool with SHA-256 and an RFC 3161 timestamp, then verifies the signer and timestamp. macOS uses a temporary keychain and PyInstaller's hardened runtime signing for the launcher and embedded libraries. CI checks the signature, submits a temporary ZIP to Apple and requires both acceptance and a successful Gatekeeper assessment.

The pipeline recomputes checksums after signing, runs native smoke tests and checks all four digests again before requesting GitHub provenance in a separate job. Verification failures for issued bundles fail CI. Check each platform's signing log and the provenance summary before describing a release as signed, notarized or attested.

## Enforce signatures on new builds

Set the GitHub Actions repository variable `CD_REQUIRE_PUBLISHER_SIGNATURE` to `true` to fail trusted Windows and macOS builds when the platform credentials are absent. Configure both platforms first. This opt-in leaves existing release downloads unchanged.

- [Android](../mobile/android/README.md) supports a durable keystore and pinned certificate. To build on GitHub, configure the documented `CD_ANDROID_*` secrets using the Base64 keystore option, manually run **Android companion preview** on main and select **publisher**. Download the separate publisher artifact. The default preview uses a throwaway key.
- [iPhone](../mobile/ios/README.md) supports a private Ad Hoc build on a trusted Mac with an Apple Distribution identity and a provisioning profile for registered devices. Keep the IPA private because the profile contains device identifiers. CI only checks the unsigned build.
- [Test dispatch and Web Push](phone-field.md) separately on cellular devices.
