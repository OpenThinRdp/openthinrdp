"""The software updates, signed, from GitHub or from the management folder.

    LATEST.txt        version=, file=<package>.tar.gz, sha256=, and when there are: major= (the newest update that changes how a
                      session connects or runs), security_since= (the last release with security fixes)
    LATEST.txt.sig    and .mldsa: its signatures (signed.py)
    <package>.tar.gz  install.sh, the files, packages of Debian (management/publish/make-update.sh)
"""
