# Copyright 2026 Alibaba Cloud
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Shared stdout failure handling for ClawEval command-line entry points."""

from __future__ import annotations

import errno
import os
import sys
from collections.abc import Callable
from typing import Any

_STDOUT_ERRNOS = frozenset({errno.EPIPE, errno.EBADF, errno.EINVAL})


def is_stdout_failure(error: OSError) -> bool:
    """Return whether an OSError came from writing to a closed stdout."""
    return isinstance(error, BrokenPipeError) or getattr(error, "errno", None) in _STDOUT_ERRNOS


def _silence_stdout() -> None:
    """Point stdout at devnull so the shutdown flush cannot raise again."""
    try:
        devnull = os.open(os.devnull, os.O_WRONLY)
        try:
            os.dup2(devnull, sys.stdout.fileno())
        finally:
            os.close(devnull)
    except (AttributeError, OSError, ValueError):
        pass


def report_stdout_failure(error: OSError) -> int:
    """Report a failed stdout write on stderr and return exit status 1."""
    try:
        sys.stderr.write(f"error: cannot write output: {error}\n")
    except OSError:
        pass
    _silence_stdout()
    return 1


def run_cli(main: Callable[[], Any]) -> int:
    """Run a CLI entry point and report closed-stdout failures cleanly."""
    try:
        result = main()
    except BrokenPipeError as error:
        return report_stdout_failure(error)
    except OSError as error:
        if is_stdout_failure(error):
            return report_stdout_failure(error)
        raise
    except SystemExit as error:
        try:
            if sys.stdout is not None:
                sys.stdout.flush()
        except OSError as flush_error:
            return report_stdout_failure(flush_error)
        raise
    if sys.stdout is not None:
        try:
            sys.stdout.flush()
        except OSError as error:
            return report_stdout_failure(error)
    if isinstance(result, int) and not isinstance(result, bool):
        return result
    return 0
