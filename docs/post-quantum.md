# Post-quantum: what OpenThinRDP protects today

Traffic recorded today can be decrypted the day a large enough quantum computer exists ("harvest now, decrypt
later"). NIST's transition plan (IR 8547) deprecates RSA and elliptic-curve key exchange after 2030; the EU asks for
national roadmaps by the end of 2026. Remote desktop sessions carry passwords, documents and screens: they are
exactly the traffic worth recording.

**OpenThinRDP 0.4.0 is, as far as we know, the first open source thin client that uses post-quantum cryptography for
the session, for its management and for its updates.** Everything below was measured on real devices and Windows
desktops, not only read in a datasheet.

## What is post-quantum

| Where | How | Since |
|---|---|---|
| **The remote desktop session** (device to Windows 11 / Windows Server 2025) | TLS 1.3 with the hybrid **X25519MLKEM768** key exchange (ML-KEM, FIPS 203, together with X25519). The device offers it on every connection; Windows takes it once the hybrid group is turned on (see below). Measured with FreeRDP 3.34.1 on the device: the desktop answered `X25519MLKEM768`, and older clients kept connecting | Debian 13 base; turned on from the manager 2.0.0 |
| **SSH between the manager and the devices** | **mlkem768x25519** (OpenSSH 10 on the device). The manager uses an OpenSSH that has it, and offers to install Microsoft's OpenSSH 10 when Windows only has its own 9.5, which has none. `SSH_PQ_ONLY=on` makes the device refuse every classic key exchange | 0.4.0 / manager 2.0.0 |
| **Updates and central settings** | every version index and configuration manifest carries a second signature, **ML-DSA-65** (FIPS 204), next to the classic one: a forgery has to break both. Once a device has seen a good one it never takes a file without it (`SIGN_PQ`, no "off"). The manager signs with the ML-DSA built into Windows (Windows 11 24H2 and Windows Server 2025 with current updates); the device checks with OpenSSL 3.5. Verified both ways | 0.4.0 |
| **WireGuard VPN** | a **pre-shared key** made by the manager, mixed into every handshake: what WireGuard offers against a quantum computer. The manager shows the lines for the server | 0.4.0 |
| **The vault of the manager** | AES-256 with keys derived from the code: symmetric cryptography, already out of reach of a quantum computer | always |
| **Web pages in the kiosk** | Chromium and Firefox use X25519MLKEM768 with every site that offers it | always |
| **Downloads of the device** | OpenSSL 3.5 offers X25519MLKEM768 to every server it downloads from (GitHub for the updates, among others) | Debian 13 base |

## What depends on Windows

- **The desktop has to turn the hybrid group on.** Windows 11 (24H2 and later) and Windows Server 2025 with current
  updates have ML-KEM in TLS, off by default. The manager turns it on for all desktops in one step: a policy
  ("ECC Curve Order") with X25519MLKEM768 first and the classic groups after it as a fallback, and the same order at
  once on the desktops that are running, so no restart is needed. The Health Center shows which desktops answered
  with ML-KEM. Older Windows versions keep the classic groups.
- **Certificates are still signed with RSA or ECDSA.** Forging one needs a quantum computer at the moment of the
  connection; recorded traffic cannot be used for it later. Post-quantum certificates for RDP will come with Windows.
  Meanwhile the manager binds the certificate of your CA to RDP on every desktop again after each renewal, and warns
  in the Health Center before one expires.
- **The sign-in inside the session** (Kerberos, NTLM) travels inside the TLS tunnel above.

## Turn it on

1. Update the devices to 0.4.0 and the manager to 2.0.0.
2. Manager > Settings > Security: if the SSH line says "classic", press **Install post-quantum OpenSSH**.
3. Same page, **Post-quantum TLS on the desktops**: **Read the desktops**, try **On one VM (test)** if you like, then
   **Enable via GPO**. **Undo (GPO)** takes it back.
4. Optional: `SSH_PQ_ONLY=on`, and for WireGuard the **WireGuard post-quantum key** button on each device.

Found something we missed, or a desktop that does not answer with ML-KEM? Tell us in
[Discussions](https://github.com/OpenThinRdp/openthinrdp/discussions).
