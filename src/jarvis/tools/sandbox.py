"""What a program Jarvis starts may see of Jarvis's own environment (ROADMAP Phase 2, piece 7).

Jarvis reads the API keys from .env into its environment (config.py), and a child process
inherits everything by default: code from the MATLAB runner could then print them with
getenv('GROQ_API_KEY'). safe_env() passes on only what Windows and the program need.

Adapted from OpenJarvis (Apache-2.0): src/openjarvis/security/subprocess_sandbox.py (build_safe_env).
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterable, Mapping

# What Windows programs need to start, find their files and write temporary ones.
SAFE_ENV_VARS = frozenset({
    "PATH", "PATHEXT", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "OS",
    "TEMP", "TMP", "USERPROFILE", "USERNAME", "COMPUTERNAME", "HOMEDRIVE", "HOMEPATH", "HOME",
    "APPDATA", "LOCALAPPDATA", "PROGRAMDATA", "PROGRAMFILES", "PROGRAMFILES(X86)", "PROGRAMW6432",
    "COMMONPROGRAMFILES", "COMMONPROGRAMFILES(X86)", "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE",
    "LANG", "LC_ALL", "TZ", "TMPDIR", "USER",
})
# Never passed on, whatever else asks for them.
SECRET_NAME = re.compile(r"KEY|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL|COOKIE|SESSION", re.IGNORECASE)


def safe_env(base: Mapping[str, str] | None = None, *, prefixes: Iterable[str] = (),
             extra: Mapping[str, str] | None = None) -> dict[str, str]:
    """The variables of `base` (Jarvis's environment by default) a child program may see.

    `prefixes` lets a program keep its own settings (MATLAB's licence: "MLM_", "LM_LICENSE");
    `extra` is added last. A name that looks like a secret is dropped even from those.
    """
    base = os.environ if base is None else base
    starts = tuple(p.upper() for p in prefixes)
    env = {k: v for k, v in base.items()
           if (k.upper() in SAFE_ENV_VARS or (starts and k.upper().startswith(starts)))
           and not SECRET_NAME.search(k)}
    for k, v in (extra or {}).items():
        if not SECRET_NAME.search(k):
            env[k] = v
    return env


__all__ = ["SAFE_ENV_VARS", "safe_env"]
