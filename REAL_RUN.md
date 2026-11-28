# Real GitHub test runbook

Follow this runbook manually in Windows PowerShell, starting from the root of a clean Sweep checkout. The agent has created only the local sibling demo repository; it has not created a GitHub repository, handled a token, or pushed to a remote. Use a new disposable **private** GitHub repository and delete it afterward if you no longer need it.

Prepare the CLI environment once in that PowerShell session:

    python -m venv .venv
    . .\.venv\Scripts\Activate.ps1
    python -m pip install -e "./sweep[dev]"

**Expected:** pip reports the editable package and its dependencies installed; the prompt shows the virtual environment is active.

## 1. Add a remote to the prepared demo app and push its initial commit

Create a private, empty GitHub repository named **sweep-demo-app** yourself.
Do not initialize it with a README, .gitignore, or license; the standalone demo
folder already has those files and its initial local commit. Replace the owner
placeholder below with your GitHub login before running the commands.

    $SweepRoot = "D:\GitHub\Hackathon"
    $DemoRepoPath = "D:\GitHub\sweep-demo-app"
    $Owner = "<your-username>"
    $RepoName = "sweep-demo-app"
    $BaseBranch = "main"
    Set-Location $DemoRepoPath
    git remote add origin "https://github.com/$Owner/$RepoName.git"
    git push -u origin $BaseBranch
    git status --short --branch

**Expected:** the remote receives the existing initial commit on main and status
shows `## main` with no changed files. The `origin` URL supplies owner/repository
to `sweep fix`; `--base $BaseBranch` configures the PR base branch.

## 2. Create a one-day token limited to this repository

In GitHub, open **Settings → Developer settings → Personal access tokens → Fine-grained tokens → Generate new token**. See [GitHub's fine-grained token guide](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/managing-your-personal-access-tokens) for current UI details.

- Set expiration to **1 day**.
- Under **Repository access**, choose **Only select repositories** and select only **sweep-demo-app**.
- Under **Repository permissions**, set **Contents: Read and write** and **Pull requests: Read and write**. Leave other permissions at their defaults; GitHub requires Metadata read-only.
- Generate the token and keep it private. Do not paste it into chat, a file, or a command literal.

In the same PowerShell window, enter it without echoing it, then set it only for this session and its child processes:

    $secureToken = Read-Host "Paste the one-day GitHub token" -AsSecureString
    $env:GITHUB_TOKEN = [System.Net.NetworkCredential]::new("", $secureToken).Password

**Expected:** PowerShell returns to the prompt without printing the token. Closing this window clears the environment variable.

## 3. Start Flagsmith, seed the sample flags, and log in

In the same PowerShell window, start the local API, seed the Sweep Demo project, and obtain its local user token:

    Set-Location $SweepRoot
    docker compose up -d --wait
    python seed/seed.py --project "Sweep Demo"
    $login = Invoke-RestMethod -Method Post -Uri "http://localhost:8000/api/v1/auth/login/" -ContentType "application/json" -Body (@{ email = "admin@example.com"; password = "supersecret123" } | ConvertTo-Json)
    $FlagsmithToken = $login.key
    $ProjectId = [int](Read-Host "Project ID printed by the seed command")

Run the setup commands from the Sweep checkout root with the virtual environment activated. The seed output prints the project ID and a JSON map of the ten feature IDs.

**Expected:** Docker reports Flagsmith healthy; the seed command prints Seed complete and all ten flag names; $login.key is available for the local API calls below. These bootstrap credentials are for this disposable development instance only.

## 4. Run the real cleanup PR command

In the PowerShell window with $env:GITHUB_TOKEN set, run from the Sweep checkout. The sample repository must have a clean main branch:

    Set-Location $SweepRoot
    . .\.venv\Scripts\Activate.ps1
    sweep fix --repo $DemoRepoPath --project-id $ProjectId --api-url "http://localhost:8000/api/v1/" --token $FlagsmithToken --base $BaseBranch --min-age-days 0 --apply --branch "flagsmith-sweep/manual-smoke"

**Expected:** output includes Planned 4 rewrite(s) in 1 file(s), a Needs human review item for the unsupported compound condition, and a Pull request URL under `https://github.com/<your-username>/sweep-demo-app/pull/<number>`. The PR body should list verdicts and evidence, checkout.js under Files changed, and the needs-human note. Copy the printed URL:

    $PrUrl = "https://github.com/$Owner/$RepoName/pull/PR_NUMBER"

## 5. Review and merge the PR in the browser

Open $PrUrl in your browser. Review the diff: supported dead branches should be removed, supported live branches kept, and the compound condition left untouched. Check the PR body for verdicts/evidence, files changed, and needs-human details. Merge using GitHub’s **Merge pull request** control.

**Expected:** GitHub shows the PR as Merged. The body names legacy_banner, new_onboarding, and show_new_checkout. Their numeric IDs are in the flags JSON printed by the seed command.

## 6. Retire the three flags after merge

Enter the three numeric feature IDs from the seed output, then run one command per rewritten flag:

    $LegacyBannerId = [int](Read-Host "ID for legacy_banner")
    $NewOnboardingId = [int](Read-Host "ID for new_onboarding")
    $ShowNewCheckoutId = [int](Read-Host "ID for show_new_checkout")

    sweep retire --project-id $ProjectId --feature-id $LegacyBannerId --pr-url $PrUrl --api-url "http://localhost:8000/api/v1/" --token $FlagsmithToken --github-token $env:GITHUB_TOKEN --confirm
    sweep retire --project-id $ProjectId --feature-id $NewOnboardingId --pr-url $PrUrl --api-url "http://localhost:8000/api/v1/" --token $FlagsmithToken --github-token $env:GITHUB_TOKEN --confirm
    sweep retire --project-id $ProjectId --feature-id $ShowNewCheckoutId --pr-url $PrUrl --api-url "http://localhost:8000/api/v1/" --token $FlagsmithToken --github-token $env:GITHUB_TOKEN --confirm

**Expected:** each command prints Retired Flagsmith flag: <flag-name> (feature id <id>). Sweep must refuse if --confirm is omitted, the PR is not merged, or the PR body does not name the requested flag.

## 7. Confirm the flags are gone

This repository’s docker-compose.yml starts the Flagsmith Management API and task processor; it does **not** include the Flagsmith web dashboard. If you have a Flagsmith UI connected to this same local instance, open project Sweep Demo, refresh its feature list, and confirm the three retired flags are absent.

If no dashboard is connected to this local API, use this read-only PowerShell check instead:

    $headers = @{ Authorization = "Token $FlagsmithToken" }
    $remaining = (Invoke-RestMethod -Uri "http://localhost:8000/api/v1/projects/$ProjectId/features/" -Headers $headers).results
    $remaining.name
    if ($remaining.name -contains "legacy_banner" -or $remaining.name -contains "new_onboarding" -or $remaining.name -contains "show_new_checkout") {
        throw "A retired feature is still present."
    }

**Expected:** none of those three names appear; the other seven seeded flags remain.

## 8. Revoke the token

In GitHub, open **Settings → Developer settings → Personal access tokens → Fine-grained tokens**, find the token created for this test, and choose **Revoke**. Clear the session variable:

    Remove-Item Env:GITHUB_TOKEN
    Remove-Variable secureToken -ErrorAction SilentlyContinue
    Remove-Variable FlagsmithToken -ErrorAction SilentlyContinue

**Expected:** GitHub marks the token revoked, and $env:GITHUB_TOKEN is no longer set in its PowerShell session.

## Manual steps still required

- Create the private disposable repository and one-day fine-grained token; push the sample app; run sweep fix --apply; review and merge the PR; run the three confirmed retire commands; verify in a UI connected to this API (or use the API check); revoke the token.
- This local Compose setup has no dashboard UI. Do not treat http://localhost:8000 as a dashboard; it is the Management API endpoint.
- Do not push the Sweep project itself or use a non-disposable repository for the real test.

## Clean Linux Action example — blocked pending a policy change

The Docker Action requires a Flagsmith Management API credential in
`master_key`. The disposable Compose stack does not configure a master key; the
seed script authenticates by logging in and receives a user token. The Action
adapter passes `master_key` directly as the Authorization header and has no
separate user-token input. A clean-runner proof against the freshly seeded local
stack would therefore have to capture and pass that generated token, which
conflicts with the current instruction not to ask for or handle any token.
Supporting the seeded stack without passing a token would require changing the
Action adapter, which is outside the feature-freeze allowance.

No clean-runner workflow was added or claimed as verified. Before that step can
be completed, decide whether a workflow may pass a short-lived token generated
inside its disposable local Flagsmith instance, or lift the feature freeze to
add an Action input for user-token authentication. The local Docker Action smoke
test used a fake API and placeholder input only; it did not validate Flagsmith
authentication.

