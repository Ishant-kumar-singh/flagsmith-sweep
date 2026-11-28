# Real GitHub test runbook

Follow this runbook manually in Windows PowerShell, starting from the root of a clean Sweep checkout. The agent has not created a repository, created or handled a token, or pushed to a remote. Use a new disposable **private** GitHub repository and delete it afterward if you no longer need it.

Prepare the CLI environment once in that PowerShell session:

    python -m venv .venv
    . .\.venv\Scripts\Activate.ps1
    python -m pip install -e "./sweep[dev]"

**Expected:** pip reports the editable package and its dependencies installed; the prompt shows the virtual environment is active.

## 1. Create an empty disposable repository

On GitHub, create a private repository named **flagsmith-sweep-real-smoke**. Leave **Add a README**, **.gitignore**, and license unchecked so the remote starts empty. Note your GitHub login.

From a clean checkout of Sweep, copy the sample app into a temporary folder, commit it, and push it to that disposable repository:

    $Owner = "YOUR_GITHUB_LOGIN"
    $RepoName = "flagsmith-sweep-real-smoke"
    $RepoPath = Join-Path $env:TEMP $RepoName
    $SamplePath = Join-Path (Get-Location) "demo\sample_app"

    if (Test-Path -LiteralPath $RepoPath) {
        throw "Remove or rename the existing test folder first: $RepoPath"
    }
    New-Item -ItemType Directory -Path $RepoPath | Out-Null
    Copy-Item -Path (Join-Path $SamplePath "*") -Destination $RepoPath -Recurse

    git -C $RepoPath init -b main
    git -C $RepoPath config user.name "YOUR_NAME"
    git -C $RepoPath config user.email "YOUR_GITHUB_NOREPLY_EMAIL"
    git -C $RepoPath add .
    git -C $RepoPath commit -m "Add sample Flagsmith app"
    git -C $RepoPath remote add origin "https://github.com/$Owner/$RepoName.git"
    git -C $RepoPath push -u origin main
    git -C $RepoPath status --short --branch

**Expected:** the push creates main in the empty repository. Status shows ## main and no changed files.

## 2. Create a one-day token limited to this repository

In GitHub, open **Settings → Developer settings → Personal access tokens → Fine-grained tokens → Generate new token**. See [GitHub's fine-grained token guide](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/managing-your-personal-access-tokens) for current UI details.

- Set expiration to **1 day**.
- Under **Repository access**, choose **Only select repositories** and select only **flagsmith-sweep-real-smoke**.
- Under **Repository permissions**, set **Contents: Read and write** and **Pull requests: Read and write**. Leave other permissions at their defaults; GitHub requires Metadata read-only.
- Generate the token and keep it private. Do not paste it into chat, a file, or a command literal.

In the same PowerShell window, enter it without echoing it, then set it only for this session and its child processes:

    $secureToken = Read-Host "Paste the one-day GitHub token" -AsSecureString
    $env:GITHUB_TOKEN = [System.Net.NetworkCredential]::new("", $secureToken).Password

**Expected:** PowerShell returns to the prompt without printing the token. Closing this window clears the environment variable.

## 3. Start Flagsmith, seed the sample flags, and log in

In the same PowerShell window, start the local API, seed the Sweep Demo project, and obtain its local user token:

    docker compose up -d --wait
    python seed/seed.py --project "Sweep Demo"
    $login = Invoke-RestMethod -Method Post -Uri "http://localhost:8000/api/v1/auth/login/" -ContentType "application/json" -Body (@{ email = "admin@example.com"; password = "supersecret123" } | ConvertTo-Json)
    $FlagsmithToken = $login.key
    $ProjectId = [int](Read-Host "Project ID printed by the seed command")

Run the setup commands from the Sweep checkout root with the virtual environment activated. The seed output prints the project ID and a JSON map of the ten feature IDs.

**Expected:** Docker reports Flagsmith healthy; the seed command prints Seed complete and all ten flag names; $login.key is available for the local API calls below. These bootstrap credentials are for this disposable development instance only.

## 4. Run the real cleanup PR command

In the PowerShell window with $env:GITHUB_TOKEN set, run from the Sweep checkout. The sample repository must have a clean main branch:

    sweep fix --repo $RepoPath --project-id $ProjectId --api-url "http://localhost:8000/api/v1/" --token $FlagsmithToken --min-age-days 0 --apply --branch "flagsmith-sweep/manual-smoke"

**Expected:** output includes Planned 3 rewrite(s) in 1 file(s), a Needs human review item for the unsupported compound condition, and Pull request created: https://github.com/<owner>/flagsmith-sweep-real-smoke/pull/<number>. The PR body should list verdicts and evidence, checkout.js under Files changed, and the needs-human note. Copy the printed URL:

    $PrUrl = "https://github.com/YOUR_GITHUB_LOGIN/flagsmith-sweep-real-smoke/pull/PR_NUMBER"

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

