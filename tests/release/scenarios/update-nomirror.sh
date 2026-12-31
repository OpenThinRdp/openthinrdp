# limit=3000
# The update from the last release where no Debian mirror answers: what the package brings is enough, also for the new
# network at the next start.
scenario() { upgrade "$LAST_RELEASE" new; }
