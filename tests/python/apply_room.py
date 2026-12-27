"""What the tests of test_apply*.py share."""

# another program takes the lock of a file it can read, says "held" and keeps it
HOLD = (
    "import fcntl,sys; f=open(sys.argv[1]); fcntl.flock(f, int(sys.argv[2]))\n"
    "print('held', flush=True); sys.stdin.read()"
)
