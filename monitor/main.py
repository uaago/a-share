"""CLI 入口：python3 main.py [--send-report] [--dry-run] [--collect-only] [--test-email] [--once]"""

import sys
from monitor.app import main

if __name__ == "__main__":
    sys.exit(main())
