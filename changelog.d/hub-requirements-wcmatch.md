### Changed

- The hash-locked tool set for the real-hub CI job moves `wcmatch` from 12.0.1 to 13.0.2 and `bracex` from 3.2.2 to 3.4. Only `scripts/real-hub-requirements.txt` changes; the Semgrep and mobsfscan sets keep their own `wcmatch` 8.x pin, which Semgrep requires.
