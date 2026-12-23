### Added
- The dependency currency check now asks OSV for Go standard library advisories when a Dockerfile, compose file, go.mod `toolchain`
  line, `.tool-versions` or `mise.toml` names an exact Go release. The row reports the advisory count and is marked KEV when one of them is on
  the CISA list. A `toolchain` line is a suggestion, so a newer installed Go is used instead, and its row says so. A `go` directive is a
  minimum and is not asked, a floating image tag such as `golang:1.25` is not asked, and a `.go-version` file is not read.
