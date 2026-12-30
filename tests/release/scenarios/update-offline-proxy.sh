# limit=5400
# The same, behind a proxy that answers apt with a sign-in page (#298).
scenario() { offline_update yes "$LAST_RELEASE" 0.5.0; }
