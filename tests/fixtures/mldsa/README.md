# ML-DSA-65 test fixtures (test only)

A throw-away key made for these tests by Windows (CNG, `OtrPq` of the manager, Windows Server 2025 build 26100): its
public half, a message and the `.mldsa` signature of that message. `run-tests.sh` checks that the OpenSSL of the device
verifies a signature made by Windows. No private key is kept anywhere; this key signs nothing else.
