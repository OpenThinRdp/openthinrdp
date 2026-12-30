# Post-quantum security, ready today

**Your remote desktops stay private, also against the quantum computers of tomorrow.** OpenThinRDP 0.4.0 protects
the session, the management and the updates with the new NIST standards, ML-KEM and ML-DSA, and the manager turns it
on across your Windows desktops in one step. To our knowledge, it is the first open source thin client to protect all
three.

## Why now

Traffic recorded today can be decrypted the day a large enough quantum computer exists ("harvest now, decrypt
later"). Remote desktop sessions carry passwords, documents and screens: exactly the traffic worth recording. NIST's
transition plan (IR 8547) retires RSA and elliptic-curve key exchange after 2030, and the EU asks for national
roadmaps by the end of 2026. With OpenThinRDP 0.4.0 you are there already.

## What is protected

| Where | How |
|---|---|
| **The remote desktop session** | TLS 1.3 with the hybrid **X25519MLKEM768** key exchange (ML-KEM, FIPS 203, together with X25519), offered by the device on every connection to Windows 11 and Windows Server 2025 |
| **SSH between the manager and the devices** | **mlkem768x25519** (OpenSSH 10). The manager installs Microsoft's OpenSSH 10 for you in one click, and `SSH_PQ_ONLY=on` makes a device accept post-quantum SSH only |
| **Updates and central settings** | every version index and configuration manifest is signed twice: **ML-DSA-65** (FIPS 204) next to the classic signature, so a forgery has to break both. Once a device or the manager has seen the post-quantum signature, it requires it from then on |
| **WireGuard VPN** | a **pre-shared key** made by the manager and mixed into every handshake, with the lines for the server ready to paste |
| **The vault of the manager** | AES-256: symmetric cryptography, already out of reach of a quantum computer |
| **Web pages in the kiosk** | Chromium and Firefox use X25519MLKEM768 with every site that offers it |
| **Downloads of the device** | OpenSSL 3.5 offers X25519MLKEM768 to every server, GitHub included |

## Proven on real desktops

- **Session:** FreeRDP 3.34.1 on a device, a Windows 11 desktop with the hybrid group on: the desktop answered
  `X25519MLKEM768`. Clients with only classic groups, TLS 1.2 and Windows' own client kept connecting.
- **SSH:** the manager and the devices negotiate `mlkem768x25519-sha256`.
- **Signatures:** made with OpenSSL 3.5 and checked by Windows, made by Windows and checked by the device. A file
  changed by a single byte is refused on both sides.

## Turn it on in four steps

1. Update the devices to 0.4.0 and the manager to 1.2.0.
2. Manager > Settings > Security and keys: if the SSH line says "classic", press **Install post-quantum OpenSSH**.
3. **Desktops and users > Desktop certificates**, **Post-quantum TLS on the desktops**: **Read the desktops**, try **On one VM (test)** if you like, then
   **Enable via GPO**. It applies at once on the running desktops and through the policy after every restart, with
   no restart needed. **Undo (GPO)** takes it back.
4. Optional: `SSH_PQ_ONLY=on`, and the **WireGuard post-quantum key** button on each device with a VPN.

The Health Center then shows, desktop by desktop, which ones answer with ML-KEM.

## Questions

**Which Windows versions do it?** Windows 11 (24H2 and later) and Windows Server 2025 with current updates have
ML-KEM built in; the manager switches it on. Older Windows versions keep connecting with the classic groups: nothing
breaks.

**Do older devices or clients stop working?** No. The hybrid group comes first and the classic ones stay after it, so
every client connects with the best it has.

**And the certificates of the desktops?** A certificate only has to hold while a connection is being made, so
recorded traffic cannot be used against it later; what must hold for years is the encryption of the session, and that
is post-quantum. The manager binds the certificate of your CA to RDP on every desktop, binds it again after each
renewal and warns before one expires. Post-quantum certificates for RDP will come with Windows, and OpenThinRDP will
use them.

**And the sign-in?** Kerberos and NTLM travel inside the post-quantum TLS tunnel.

**Does it slow anything down?** The hybrid key exchange adds about two kilobytes to the first handshake of a
connection. Nothing else changes.

Using it on your desktops? Tell us in [Discussions](https://github.com/OpenThinRdp/openthinrdp/discussions) what you
see in the Health Center.
