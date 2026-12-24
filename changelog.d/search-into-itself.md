### Added
- The destructive-command guard now warns when a recursive `grep`, `rg`, `ugrep` or `find -exec grep` writes its result into a folder it searches, which in the worst case grows the file until the disk is full. It never blocks. A plain `rg ... > file` stays quiet, because ripgrep leaves that file out. `$TMPDIR` is followed; other variables, globs and `bash -c` bodies are not.
