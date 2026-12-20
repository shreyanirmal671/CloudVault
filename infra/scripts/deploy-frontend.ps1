<#
.SYNOPSIS
  Deploys the built React app to AWS Amplify Hosting.

.DESCRIPTION
  Reads the Terraform outputs, writes the matching config.json into a copy of
  the build, zips it and uploads it to the Amplify branch as a manual deploy.
  Needs only the AWS CLI and Terraform, plus the tar.exe that ships with
  Windows, or the zip command on Linux and macOS (as in GitHub Actions).

.EXAMPLE
  cd app/frontend; npm run build; cd ../..
  .\infra\scripts\deploy-frontend.ps1
#>
param(
    [string]$Env = "dev",
    [string]$DistPath = "app/frontend/dist"
)

$ErrorActionPreference = "Stop"

# Paths are relative to the repository root, wherever the script is run from.
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "../..")).Path
if (-not [System.IO.Path]::IsPathRooted($DistPath)) {
    $DistPath = Join-Path $RepoRoot $DistPath
}

if (-not (Test-Path (Join-Path $DistPath "index.html"))) {
    throw "No index.html in '$DistPath'. Build the site first: cd app/frontend; npm run build"
}

# Runs an aws command and turns its JSON answer into an object; stops on failure.
function Invoke-AwsJson {
    param([string[]]$Arguments)
    $output = & aws @Arguments --output json
    if ($LASTEXITCODE -ne 0) { throw "aws $($Arguments -join ' ') failed (exit code $LASTEXITCODE)." }
    return ($output -join "`n") | ConvertFrom-Json
}

Write-Host "Reading Terraform outputs for '$Env'..."
$tfDir = Join-Path $RepoRoot "infra/envs/$Env"
$tfJson = & terraform "-chdir=$tfDir" output -json
if ($LASTEXITCODE -ne 0) { throw "terraform output failed. Did you run terraform apply in infra/envs/$Env?" }
$tf = ($tfJson -join "`n") | ConvertFrom-Json

$appId       = $tf.amplify_app_id.value
$branchName  = $tf.amplify_branch_name.value
$frontendUrl = $tf.frontend_url.value
foreach ($name in "amplify_app_id", "amplify_branch_name", "frontend_url", "api_url", "cognito_domain_url", "cognito_client_id") {
    if (-not $tf.$name.value) { throw "Terraform output '$name' is missing. Run terraform apply first." }
}

$workDir = Join-Path ([System.IO.Path]::GetTempPath()) ("cloudvault-deploy-" + [guid]::NewGuid())
$siteDir = Join-Path $workDir "site"
$zipPath = Join-Path $workDir "site.zip"

try {
    Write-Host "Preparing the site in $siteDir..."
    New-Item -ItemType Directory -Path $siteDir -Force | Out-Null
    Copy-Item -Path (Join-Path $DistPath "*") -Destination $siteDir -Recurse -Force

    $config = [ordered]@{
        apiBaseUrl      = $tf.api_url.value.TrimEnd("/")
        authMode        = "cognito"
        cognitoDomain   = $tf.cognito_domain_url.value
        cognitoClientId = $tf.cognito_client_id.value
        redirectUri     = "$frontendUrl/"
        cognitoScopes   = "openid email"
    }
    # Write UTF-8 without a byte-order mark so the browser parses it cleanly.
    $configJson = $config | ConvertTo-Json
    [System.IO.File]::WriteAllText((Join-Path $siteDir "config.json"), $configJson, (New-Object System.Text.UTF8Encoding($false)))

    Write-Host "Zipping..."
    # Files must sit at the root of the zip (index.html, not ./index.html).
    # Windows PowerShell 5.1 has no $IsWindows, so also check for the Desktop edition.
    $onWindows = ($PSVersionTable.PSEdition -eq "Desktop") -or $IsWindows
    if ($onWindows) {
        # Windows' own tar.exe (bsdtar) can write zip files; Git's tar cannot.
        $tarExe = Join-Path $env:SystemRoot "System32\tar.exe"
        if (-not (Test-Path $tarExe)) { $tarExe = "tar" }
        $items = Get-ChildItem -Path $siteDir -Name
        & $tarExe -a -c -f $zipPath -C $siteDir @items
        if ($LASTEXITCODE -ne 0) { throw "tar failed to create $zipPath." }
    } else {
        # Linux and macOS: zip stores paths relative to the current folder.
        Push-Location $siteDir
        try {
            & zip -r -q $zipPath .
            if ($LASTEXITCODE -ne 0) { throw "zip failed to create $zipPath. Is the zip command installed?" }
        }
        finally {
            Pop-Location
        }
    }

    Write-Host "Creating the Amplify deployment..."
    $deployment = Invoke-AwsJson @("amplify", "create-deployment", "--app-id", $appId, "--branch-name", $branchName)
    $jobId = $deployment.jobId

    Write-Host "Uploading the zip (job $jobId)..."
    Invoke-WebRequest -Uri $deployment.zipUploadUrl -Method Put -InFile $zipPath -ContentType "application/zip" -UseBasicParsing | Out-Null

    Write-Host "Starting the deployment..."
    Invoke-AwsJson @("amplify", "start-deployment", "--app-id", $appId, "--branch-name", $branchName, "--job-id", $jobId) | Out-Null

    $status = ""
    do {
        Start-Sleep -Seconds 5
        $job = Invoke-AwsJson @("amplify", "get-job", "--app-id", $appId, "--branch-name", $branchName, "--job-id", $jobId)
        $status = $job.job.summary.status
        Write-Host "  status: $status"
    } while ($status -notin @("SUCCEED", "FAILED", "CANCELLED"))

    if ($status -eq "SUCCEED") {
        Write-Host ""
        Write-Host "Deployed. Open $frontendUrl" -ForegroundColor Green
    } else {
        throw "Deployment $jobId ended with status $status. See the Amplify console for details."
    }
}
finally {
    if (Test-Path $workDir) { Remove-Item -Recurse -Force $workDir }
}
