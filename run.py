import sys
from rk_s98_daemon.main import main

if __name__ == '__main__':
    if len(sys.argv) == 1:
        # Default to 'run' if no argument is passed
        sys.argv.append('run')
    main()
