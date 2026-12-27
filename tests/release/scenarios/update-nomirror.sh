# limit=3000
# The update from the last release where no Debian mirror answers: the device stays on its old network and works.
scenario() { upgrade "$LAST_RELEASE" old; }
