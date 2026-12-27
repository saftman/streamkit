# Review a StreamKit pull request

Volunteer reviews are welcome. Pick something you can verify independently, such as a command on Windows, a keyboard interaction on the dashboard or a setup guide on a clean machine.

1. Open a [ready PR without a review](https://github.com/saftman/streamkit/pulls?q=is%3Apr+is%3Aopen+-is%3Adraft+review%3Anone). If the queue is empty, the [release checks](https://github.com/saftman/streamkit/milestone/9) list useful verification tasks.
2. Read the linked issue and the changed files. Note the commit you reviewed. If you run the change locally, use a throwaway folder and profile with sample data. Review workflow changes before running any commands from a contribution.
3. Use **Files changed → Review changes → Comment**. Describe the path you checked, your OS or browser, what happened and any concerns. Use inline comments to point out a concrete problem. One verified observation is enough to help.

| If you know… | Try checking… |
| --- | --- |
| OBS or MediaMTX | Setup, scene discovery, relay status and connection recovery with local test video |
| Frontend or accessibility | Keyboard access, missing or loading states and narrow layouts |
| Python or packaging | Error paths, side effects, compatibility and clean installation |
| Technical writing | Commands and links from a fresh checkout |

Example review:

> Tested commit `abc1234` on Windows with Python 3.11. The CLI starts from a clean wheel install. The dashboard renders at 390 px. The OBS connection check was outside this review.

Code owners handle the final review and merge. GitHub Actions reports CI results in the PR checks. Automated labels organize the queue.
