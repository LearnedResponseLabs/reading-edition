# Security

Report suspected vulnerabilities through GitHub's private vulnerability reporting: open this repository's
**Security** tab and select **Report a vulnerability**. Do not open public issues for vulnerabilities or include
credentials or private edition records in a public report. If the form is unavailable or you cannot use it,
email [learnedresponselabs@gmail.com](mailto:learnedresponselabs@gmail.com).

## Trust and deployment

The local server binds to localhost by default and has no login. It is intended for a trusted reader on their own
machine, not multi-user hosting. A reachable client can read the edition and cached sources and write the served
reviewer's ledger. Binding another address with `--host` exposes that access to the reachable network.

Edition inputs are trusted configuration: they name local files, source caches, Lean projects, optional subprocesses
and JavaScript reading aids. Do not build or serve an edition from untrusted configuration. A public static export is
a separate output with the working server and local links removed; inspect it before publishing.

Snapshots, mathematics checks and browser view checks render pages with headless Chromium when Playwright and a
compatible browser are installed. Those pages can run JavaScript and load their configured resources. The browser
is a renderer for trusted inputs, not an isolation boundary for hostile editions.
