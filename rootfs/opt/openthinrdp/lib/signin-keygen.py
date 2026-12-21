#!/usr/bin/python3
# signin-keygen.py FILE: a new RSA 2048 key made by the TPM for signing in with a PIN or a badge (signin-key.sh enroll).
# Its authorization on stdin (32 characters, signin-key.sh auth_of: never the secret itself), so it is never an
# argument a process list would show (openssl genpkey takes it only as -pkeyopt user-auth:...). The key's parent is
# the endorsement hierarchy (0x4000000B): its primary key needs no password and is the same at every start (the owner
# hierarchy often has a password set by the system the device came with). FILE: the key as the TPM wraps it (TSS2
# PRIVATE KEY), of use only in this TPM and only with the authorization.
# Runs with OPENSSL_CONF=lib/openssl-tpm2.cnf (the providers default and tpm2, the TPM one with our endorsement patch).
import ctypes
import os
import re
import sys

if len(sys.argv) != 2:
    sys.exit("usage: signin-keygen.py FILE (the authorization on stdin)")
os.umask(0o077)      # the key file is made 0600: the wrapped private key is for root alone
auth = sys.stdin.readline().rstrip("\r\n").encode()
if not re.fullmatch(rb"[0-9a-f]{32}", auth):
    sys.exit("the authorization must be 32 hexadecimal characters")

c = ctypes.CDLL("libcrypto.so.3")
vp, cp = ctypes.c_void_p, ctypes.c_char_p
c.OSSL_PROVIDER_load.restype = vp
c.OSSL_PROVIDER_load.argtypes = [vp, cp]
c.EVP_PKEY_CTX_new_from_name.restype = vp
c.EVP_PKEY_CTX_new_from_name.argtypes = [vp, cp, cp]
c.EVP_PKEY_keygen_init.argtypes = [vp]
c.EVP_PKEY_CTX_ctrl_str.argtypes = [vp, cp, cp]
c.EVP_PKEY_generate.argtypes = [vp, ctypes.POINTER(vp)]
c.EVP_PKEY_CTX_free.argtypes = [vp]
c.EVP_PKEY_free.argtypes = [vp]
c.BIO_new_file.restype = vp
c.BIO_new_file.argtypes = [cp, cp]
c.PEM_write_bio_PrivateKey.argtypes = [vp, vp, vp, vp, ctypes.c_int, vp, vp]
c.BIO_free_all.argtypes = [vp]
c.ERR_print_errors_fp.argtypes = [vp]
libc = ctypes.CDLL(None)
libc.fdopen.restype = vp
libc.fdopen.argtypes = [ctypes.c_int, ctypes.c_char_p]
libc.fflush.argtypes = [vp]

# the output file first, so that an unwritable FILE is told as that and not as a TPM failure
try:
    os.close(os.open(sys.argv[1], os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600))
except OSError as e:
    sys.exit("cannot write %s: %s" % (sys.argv[1], e.strerror))

def drop_file():
    try:
        os.unlink(sys.argv[1])      # no empty or partial key file is left behind
    except OSError:
        pass

for name in (b"tpm2", b"default"):
    if not c.OSSL_PROVIDER_load(None, name):
        drop_file()
        sys.exit("the OpenSSL provider %s is missing" % name.decode())
ctx = c.EVP_PKEY_CTX_new_from_name(None, b"RSA", b"provider=tpm2")
key = vp()
ok = bool(ctx) and c.EVP_PKEY_keygen_init(ctx) > 0
for k, v in ((b"bits", b"2048"), (b"parent", b"0x4000000B"), (b"user-auth", auth)):
    ok = ok and c.EVP_PKEY_CTX_ctrl_str(ctx, k, v) > 0
ok = ok and c.EVP_PKEY_generate(ctx, ctypes.byref(key)) > 0
bio = c.BIO_new_file(sys.argv[1].encode(), b"w") if ok else None
ok = ok and bool(bio) and c.PEM_write_bio_PrivateKey(bio, key, None, None, 0, None, None) > 0
if bio:
    c.BIO_free_all(bio)
if key:
    c.EVP_PKEY_free(key)
if ctx:
    c.EVP_PKEY_CTX_free(ctx)
if not ok:
    c.ERR_print_errors_fp(libc.fdopen(2, b"w"))      # the OpenSSL error queue: missing provider, TPM busy, bad parent
    libc.fflush(None)
    drop_file()
sys.exit(0 if ok else "the TPM did not make the key")
