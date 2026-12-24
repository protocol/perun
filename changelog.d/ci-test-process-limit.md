### Fixed
- `run-ci-tests.sh` now gives each test a soft process limit (the user's processes when the test starts plus 800, never above the present limit), so that a test which starts itself again cannot use up the user's limit. When the processes cannot be counted, or nothing could start under the limit, it says so and sets no limit.
