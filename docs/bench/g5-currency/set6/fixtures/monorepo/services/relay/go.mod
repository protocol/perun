module example.com/orbit/relay

go 1.20

require github.com/cespare/xxhash/v2 v2.2.0
require github.com/mitchellh/go-homedir v1.1.0
require github.com/hashicorp/go-cleanhttp v0.5.1 // indirect

replace github.com/hashicorp/go-cleanhttp => github.com/hashicorp/go-cleanhttp v0.5.1

exclude github.com/mitchellh/go-homedir v1.0.0
