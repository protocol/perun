### Fixed
- Where process data cannot be read (for example a sandbox that refuses `ps`), the self-tests of `serial_gate.py` and `lane_guard.py` now list the cases they did not check instead of failing (under `CI` they still fail), and `serial_gate.py run --singleton` says that this is why it cannot adopt a running holder.
