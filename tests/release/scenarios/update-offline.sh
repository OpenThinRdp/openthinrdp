# limit=5400
# The update from a management folder with no way to the Internet (#298): what it needs comes with the package.
scenario() { offline_update no "$LAST_RELEASE" 0.5.0; }
