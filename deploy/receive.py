"""Read environment over the authenticated SSH channel without shell evaluation."""

import json
import os
import sys

if __name__ == "__main__":
    env = json.load(sys.stdin)
    os.execve("/bin/bash", ["bash", "deploy/deploy-vm.sh"], {**os.environ, **env})
