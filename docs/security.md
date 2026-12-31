# Security model

A thin client is a public-facing device: anyone can sit at it. OpenThinRDP assumes that whoever is at the
keyboard is untrusted and that the management folder is readable by the devices only.

## What protects what

- **No shell for the user.** The window manager is part of the kiosk: no menus, no key bindings. The user gets the
  sign-in screen with its pages, FreeRDP and, where a web page is set, the browser of `BROWSER`. A terminal opens
  only from the settings dialog (below).
- **What the browser may do.** Chromium, Brave, Chrome and Edge: no downloads, file dialogs, extensions, developer
  tools, guest or incognito windows, and no local files. Firefox ESR: no extensions, developer tools, private
  windows or local files, but its policies do not forbid downloads and file dialogs. With `WEB_BUTTON=app` every
  browser opens only the allowed sites.
- **No text consoles.** Ctrl+Alt+F1..F12 do not leave X (`DontVTSwitch`), there are no spare consoles with a
  login prompt (`NAutoVTs=0`), and the `kiosk` account is locked: no password opens it. A service runs the screen
  as that account on tty1.
- **Diagnostics without a PIN** (the ℹ button of the sign-in form): it shows the network, the remote desktop hosts
  and the management folder the device is set to, whether they answer, and the last events. No secret is shown and
  no setting can be changed. Its buttons test the hardware and send the diagnostics to the administrator. The report
  of the hardware test, which names neither the device nor the network, can also be sent to the project: by the device
  itself, no browser opens ([what is sent](privacy.md#what-a-device-sends)).
- **Settings dialog behind a PIN** (`SETTINGS_PIN_SHA256`). Without a PIN anyone at the device can point it to
  another broker, or to a management folder of their own, whose [scripts](management.md) run as root: set a settings
  PIN, and `CONFIG_SIGNED=required` ([signed configuration](management.md#signed-configuration)). The "Terminal"
  button of the dialog opens a shell as the `kiosk` user.
  The hash of the PIN is readable by root only (not in the settings files the `kiosk` user reads): the dialog asks
  root to check what is typed, with the lockout of five wrong PINs, so a short PIN cannot be reversed offline.
- **`kiosk` has no sudo:** it asks the daemon `otrd`, which does only a closed list of operations and checks every
  value of them (`otr/daemon/operations.py`).
- **No password in the image.** `root` is locked; `otradmin` has no password unless you set a hash in
  `build.conf`; SSH is off by default and accepts only keys.
- **Signed updates.** A package is installed only with a valid signature (verified with `sqv`): the
  project key, or with `UPDATE_FROM=share` also your own key ([management.md](management.md#signed-updates)),
  and a matching hash; never an older version unless `UPDATE_TO` names it. A post-quantum signature is checked too
  once the device has its key ([management.md](management.md#post-quantum-signatures)).
- **Credentials.** The user's password goes to FreeRDP through a file descriptor, never on its command line. It is
  not kept on the device, except when `REMEMBER_PASSWORD=on` (the password of the default user) or when the device
  signs people in with a PIN or a badge without a certificate authority: then it is a secret of the device, as below.
  The Wi-Fi key and the management folder password are never reported or printed back. The settings PIN hash is
  never written to the status files.
- **The device's secrets in the TPM, when there is one.** The secrets the device keeps are the management folder
  password, the Wi-Fi keys, the SSH host keys, the VPN keys, profile and password, the 802.1X password and the private
  key of the 802.1X certificate ([configuration.md](configuration.md#8021x-and-wi-fi-enterprise)), the remembered
  password, and the credentials of the people who sign in with a PIN or a badge. With Tailscale, it also keeps its
  own key in its own folder, outside the TPM. With a TPM 2.0 (most PCs and thin clients since about 2016)
  they are kept in `/etc/openthinrdp/sealed/`, encrypted with a key that never leaves the TPM
  (`systemd-creds --with-key=tpm2`), and decrypted at every start into `/run/openthinrdp/secrets/`, in memory
  only, before the network and SSH start. A disk or eMMC taken out of the device, or an image of it, gives
  nothing. They are bound to the TPM only, not to firmware measurements (PCRs), so a BIOS update or a Secure Boot
  change does not lose them. Devices set up before move their plain files into the TPM at the next start; the
  status file says which mode a device is in (`SECRETS=tpm` or `SECRETS=file (no TPM)`, also in the manager).
  Without a TPM they stay in root-only files (600), as before, so older PCs keep working. The folder password, the
  Wi-Fi key and the 802.1X certificate key keep their usual paths, links to the copy in memory, so the network configuration never changes; a
  secret is read back from the TPM and compared before its plain file is deleted. `TPM_SECRETS=off` (central or per
  device) keeps a device out of the TPM, and puts back in root-only files the secrets of a device that had them there,
  at the next start; set centrally, it counts from the first start after the update. To roll it out, set it off in
  `common.conf`, on for one device, restart that one twice, then remove the line.
  Wrong PINs and badges make the device wait, and 20 of them (one forgiven an hour, getting in clears none) block it until
  the manager unblocks it. A badge signs in only while the sign-in screen asks for it, or when it ended a session.
  Where somebody signs in with a PIN or a badge and a certificate, the `kiosk` account can use the TPM: once the
  manager has set the password of its lockout, it can close the TPM with wrong tries, not clear it nor read secrets.
  The credentials of the people who sign in with a PIN or a badge are each sealed under that person's own secret, and
  only with a TPM; what holds on a stolen device, and what does not, is in [manager.md](manager.md#access-pin-and-badge-instead-of-the-windows-password).
  If the TPM is cleared or replaced, or the disk moved to another device, the secrets cannot be read: an event
  says so, the SSH host keys are created again, and the other secrets must be set again.

- **Remote screen only through SSH.** x11vnc and the viewer's WebSocket bridge listen on 127.0.0.1 only, run as the
  account that owns the screen (not root), start only when an administrator asks over SSH (`otradmin`, key login)
  and need a one-time password. While the remote screen is on, the device says so on its screen and its event log
  records start and end; it stops by itself after 2 hours. `REMOTE_SCREEN=off` turns it off, `REMOTE_CONSENT=ask`
  makes it wait for a yes from the user of the device ([management.md](management.md#remote-screen)).

## Known limits

- Every managed device holds the account of the management folder (`smb.cred`): a stolen device without a TPM gives
  its holder that account. Give it write access to
  `status\` only and read access to the rest of the management folder ([management.md](management.md#account)):
  then that account cannot change the settings of the other devices nor offer them anything to install. Change
  the password if a device is lost (`MGMT_PASSWORD` in the central settings rotates it on every device that can
  still reach the folder).
- The management folder is trusted: whoever can write `config\` can change the settings of every device
  (within the validation rules) and can make devices mount another folder, unless the devices require
  [signed configuration](management.md#signed-configuration). Updates still need a valid signature (the project key,
  or your own key).
- `RDP_CERT=ignore` accepts any server certificate. The default `tofu` trusts the first certificate seen per
  server; `verify` requires certificates trusted by the system.
- The PIN is a speed bump, not a vault. The manager stores it salted and stretched (PBKDF2-SHA256, 600,000
  iterations, about 0.2 s per try on a thin client): a 6-digit PIN takes days to brute-force from a stolen
  disk, a 4-digit one less than an hour, so use 6 digits or more. A PIN set by 0.1.4 or earlier is a
  plain SHA-256 and still works; the first time the right PIN is typed it is stored the new way.
- The disk is not encrypted as a whole. The code is public and the device keeps little about its users (the events
  name them, the browser keeps its cookies), so only the secrets above are protected, and only with a TPM. Without
  one, physical access to the disk gives them. With one,
  the whole device in someone's hands still starts and uses them, like any device that boots unattended; lock the
  firmware setup and USB boot with a BIOS password, and rotate the folder password if a device is lost. Plain
  copies deleted when the secrets moved into the TPM may survive in flash memory blocks until overwritten.

Report security problems privately to the maintainers (GitHub security advisories) rather than in a public issue.
