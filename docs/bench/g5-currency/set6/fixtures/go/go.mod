module example.com/orbit/svc

go 1.19

require github.com/olekukonko/tablewriter v0.0.5
require github.com/cenkalti/backoff/v4 v4.2.0
require github.com/hashicorp/go-version v1.6.0
require github.com/robfig/cron/v3 v3.0.0
require github.com/dgraph-io/ristretto v0.1.1
require github.com/segmentio/ksuid v1.0.4
require github.com/mattn/go-isatty v0.0.16 // indirect

replace example.com/orbit/shared => ./shared

exclude github.com/dgraph-io/ristretto v0.1.0
