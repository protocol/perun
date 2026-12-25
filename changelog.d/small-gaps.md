### Added
- The health command (`scripts/perun_doctor.py`) has a new informational row, `installed skills`: for each AI tool folder in the project and in your home folder, how many Perun skills it holds, their version, and whether they are links to the `.claude` copy.
- C seeds for buffer overflows on the stack and on the heap (`cppcheck`), and for text from the caller copied without a length check (`flawfinder`). The coverage page names them; these classes stay partial, because `flawfinder` reports every `memcpy`, checked or not.
- The API inventory rules now say why FastAPI's built-in documentation pages are not reported.
- The contributor guide says how a registered test file is run.
