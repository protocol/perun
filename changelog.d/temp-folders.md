### Fixed
- Review runs no longer leave the scanners' temporary folders behind: the hub gives each scanner its own run folder as `TMPDIR` and
  removes it when the run ends. The SBOM file that the run names is still kept.
- An interrupted review run (SIGINT, SIGTERM or SIGHUP) now stops the scanner it is running, prints the rows of the scanners that had
  finished and one line that names what is missing, and exits 130, 143 or 129. Before, the run removed its folder and went on.
