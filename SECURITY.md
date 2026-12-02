# Security

Please do not report security issues in public issues or pull requests.

Use GitHub's private vulnerability reporting instead: **Security** tab → **Report a vulnerability**.
We will answer there.

## Design notes

- The runner never writes host paths, user names or environment values into `result.json`.
- It takes the GitHub token from `gh auth token` or `GH_TOKEN` and never logs it.
- The Google Cloud setup creates no key files; builds run as a service account that may only write logs.
