# Encrypted personal space

[简体中文](vault.zh-CN.md) · [Desktop](desktop.md) · [Portable backups](backup.md)

Choose **Encrypted space** in the desktop window. Set a unique passphrase of at least 12 characters, confirm it and save it in a password manager. Each new session needs that passphrase. **A lost passphrase cannot be recovered.** The personal database stays encrypted on disk while the service runs.

## Start fresh or copy personal data once

On first use, choose whether to start empty or copy the existing local personal space. Wait for important tasks to finish and stop the old service before copying. The copy includes your conversations, notes, memories, goals and to-dos. It leaves behind active assignments and worker authorizations. Check the new space before relying on it.

**The original remains readable on disk.** The two spaces are independent. New activity in one does not update the other. Protect older files and backups with disk encryption. Choosing the ordinary personal space later opens the separate plaintext database.

To create an empty encrypted space and start the service from a terminal, run the following command once.

```sh
contextdock personal --create-vault
```

To copy your existing personal space during creation, use this command instead.

```sh
contextdock personal --create-vault --import-existing
```

The commands refuse to replace an existing vault. To unlock it on subsequent starts, enter the passphrase at the prompt.

```sh
contextdock personal --vault
```

The default vault path is `~/.contextdock/personal/assistant.cdvault`. The default plaintext personal database remains `assistant.sqlite3` in the same directory. Use the same `--home` before the command if you chose another data directory. Project journals and MCP tools using project data are separate.

## Back up or move the encrypted space

The next command copies the encrypted file even while locked. Choose a new filename.

```sh
contextdock backup --vault ./personal.cdvault
```

The copy contains the encrypted database, including any temporary authorizations present at that instant. It requires the existing passphrase. The copy operation cannot verify its contents while locked. Test a restore into a fresh local directory before removing any originals.

```sh
contextdock --home ./new-home restore --vault ./personal.cdvault
contextdock --home ./new-home personal --vault
```

Restore authenticates the entire copy, validates the schema, drops active assignments and worker authorizations, and saves a fresh encrypted database with the same passphrase. It never merges or overwrites a vault. Use the restore command to avoid carrying active work to another device. Only restore copies that you trust. A valid older copy can still contain out-of-date data.

The [`backup --encrypt` command](backup.md) exports the **ordinary personal space** to a `.cdenc` file. Use `backup --vault` for this encrypted space.

## Protection and limits

- Each vault uses a random 16-byte salt and a key derived in memory with scrypt (N = 131072, r = 8, p = 1). Every changed database image uses AES-256-GCM with a fresh random 12-byte nonce. SQLite opens the decrypted image in memory. Temporary tables and journals stay in memory. The on-disk lock file contains no personal records.
- Use a **private local disk** that supports file locking, hard links and atomic replacement. Avoid network mounts and live cloud-sync folders. The vault requires SQLite serialization support. If unavailable, startup fails without creating a plaintext substitute.
- Each transaction reads the entire image, and each change rewrites it. The maximum image size is **128 MiB**. Key derivation needs about 128 MiB of RAM. Large databases need several times their size in free memory. Keep a recent verified backup.
- Stop the service when finished. While unlocked, authorized devices and workers can use the data according to their permissions. File names, size, timestamps, process memory, OS swap, crash dumps, browser storage, model-provider logs, external tools and their working files remain outside vault encryption. Use full-disk encryption and a screen lock.
