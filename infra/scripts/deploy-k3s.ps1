<#
.SYNOPSIS
  Deploys CloudVault with Helm to the k3s server on EC2, using AWS storage and Cognito.

.DESCRIPTION
  Reads the Terraform outputs, fetches the k3s kubeconfig through SSM Run Command,
  waits while you open an SSM port-forwarding tunnel to the Kubernetes API, creates
  the ECR pull secret and runs helm upgrade --install.

  Needs: AWS CLI, Session Manager plugin, Terraform, kubectl and helm.
  The images must already be in ECR (the "Deploy dev" workflow pushes them for
  every commit on main): cloudvault-backend:k8s-<Tag> and cloudvault-frontend:<Tag>.

  Nothing is written to the repository. The kubeconfig (an admin credential for the
  cluster) and the generated values file go to $env:TEMP.

.EXAMPLE
  .\infra\scripts\deploy-k3s.ps1
  .\infra\scripts\deploy-k3s.ps1 -Tag 0123abcd...   # a commit that was deployed from main
#>
param(
    [string]$Env = "dev",
    [string]$Tag = ""
)

$ErrorActionPreference = "Stop"
$Region = "ap-southeast-2"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "../..")).Path
$Utf8NoBom = New-Object System.Text.UTF8Encoding($false)

# Runs an aws command and turns its JSON answer into an object; stops on failure.
function Invoke-AwsJson {
    param([string[]]$Arguments)
    $output = & aws @Arguments --region $Region --output json
    if ($LASTEXITCODE -ne 0) { throw "aws $($Arguments[0]) $($Arguments[1]) failed (exit code $LASTEXITCODE)." }
    return ($output -join "`n") | ConvertFrom-Json
}

# Runs an aws command whose failure is expected and handled by the caller.
# Windows PowerShell 5.1 turns redirected stderr into a terminating error when
# $ErrorActionPreference is Stop, so relax it just for this call.
function Invoke-AwsQuiet {
    param([string[]]$Arguments)
    $previous = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        $output = & aws @Arguments --region $Region --output json 2>$null
        return @{ Ok = ($LASTEXITCODE -eq 0); Output = ($output -join "`n") }
    }
    finally {
        $ErrorActionPreference = $previous
    }
}

# Stops with a clear message when a native command (kubectl, helm, ...) fails.
function Assert-LastExit {
    param([string]$What)
    if ($LASTEXITCODE -ne 0) { throw "$What failed (exit code $LASTEXITCODE)." }
}

if (-not $Tag) {
    $Tag = (& git -C $RepoRoot rev-parse HEAD).Trim()
    Assert-LastExit "git rev-parse HEAD"
}
Write-Host "Image tag: $Tag"

# ---------- Terraform outputs ----------
Write-Host "Reading Terraform outputs for '$Env'..."
$tfJson = & terraform "-chdir=$(Join-Path $RepoRoot "infra/envs/$Env")" output -json
Assert-LastExit "terraform output"
$tf = ($tfJson -join "`n") | ConvertFrom-Json

$required = @(
    "k3s_instance_id", "ecr_repository_url", "frontend_ecr_repository_url",
    "files_bucket_name", "table_name", "downloads_topic_arn",
    "cognito_user_pool_id", "cognito_client_id", "cognito_domain_url"
)
foreach ($name in $required) {
    if (-not $tf.$name.value) { throw "Terraform output '$name' is missing. Run terraform apply first." }
}
$instanceId   = $tf.k3s_instance_id.value
$backendRepo  = $tf.ecr_repository_url.value
$frontendRepo = $tf.frontend_ecr_repository_url.value
$registry     = $backendRepo.Split("/")[0]

# ---------- Check the images exist before touching the cluster ----------
foreach ($image in @(
        @{ Repo = "cloudvault-backend"; Tag = "k8s-$Tag" },
        @{ Repo = "cloudvault-frontend"; Tag = $Tag })) {
    $found = Invoke-AwsQuiet @("ecr", "describe-images", "--repository-name", $image.Repo, "--image-ids", "imageTag=$($image.Tag)")
    if (-not $found.Ok) {
        throw "Image $($image.Repo):$($image.Tag) is not in ECR. Merge to main (or run the 'Deploy dev' workflow) first, or pass -Tag with a deployed commit."
    }
}

# ---------- Kubeconfig through SSM Run Command ----------
Write-Host "Fetching the k3s kubeconfig from $instanceId through SSM..."
$paramsFile = Join-Path $env:TEMP "cloudvault-ssm-params.json"
[System.IO.File]::WriteAllText($paramsFile, '{"commands":["sudo cat /etc/rancher/k3s/k3s.yaml"]}', $Utf8NoBom)
try {
    $sent = Invoke-AwsJson @(
        "ssm", "send-command",
        "--instance-ids", $instanceId,
        "--document-name", "AWS-RunShellScript",
        "--comment", "CloudVault: read k3s kubeconfig",
        "--parameters", "file://$paramsFile"
    )
}
finally {
    Remove-Item -Force $paramsFile -ErrorAction SilentlyContinue
}
$commandId = $sent.Command.CommandId

$invocation = $null
for ($i = 0; $i -lt 30; $i++) {
    Start-Sleep -Seconds 2
    # Right after send-command the invocation may not exist yet: treat errors as "still waiting".
    $result = Invoke-AwsQuiet @("ssm", "get-command-invocation", "--command-id", $commandId, "--instance-id", $instanceId)
    if (-not $result.Ok) { continue }
    $invocation = $result.Output | ConvertFrom-Json
    if ($invocation.Status -notin @("Pending", "InProgress", "Delayed")) { break }
}
if (-not $invocation -or $invocation.Status -ne "Success") {
    $status = if ($invocation) { $invocation.Status } else { "no answer" }
    $errText = if ($invocation) { $invocation.StandardErrorContent } else { "" }
    throw "Could not read the kubeconfig ($status). Is the instance running and k3s installed? $errText"
}

$kubeconfig = Join-Path $env:TEMP "k3s.yaml"
$kubeText = $invocation.StandardOutputContent -replace "server:\s*https://[^\s]+", "server: https://127.0.0.1:6443"
[System.IO.File]::WriteAllText($kubeconfig, $kubeText, $Utf8NoBom)
Write-Host "Saved the kubeconfig to $kubeconfig (it is an admin credential: don't share or commit it)."

# ---------- Tunnel to the Kubernetes API ----------
Write-Host ""
Write-Host "Open a SECOND terminal and run this, then keep it open:" -ForegroundColor Yellow
Write-Host "  aws ssm start-session --region $Region --target $instanceId --document-name AWS-StartPortForwardingSession --parameters portNumber=6443,localPortNumber=6443" -ForegroundColor Cyan
Write-Host ""
Read-Host "Press Enter when it says 'Waiting for connections'"

& kubectl --kubeconfig $kubeconfig get nodes
Assert-LastExit "kubectl get nodes (is the tunnel open?)"

# ---------- ECR pull secret (valid 12 hours) ----------
Write-Host "Creating the ECR pull secret 'ecr'..."
$password = (& aws ecr get-login-password --region $Region)
Assert-LastExit "aws ecr get-login-password"
$auth = [Convert]::ToBase64String([System.Text.Encoding]::UTF8.GetBytes("AWS:$password"))
$dockerConfig = @{ auths = @{ $registry = @{ username = "AWS"; password = $password; auth = $auth } } } | ConvertTo-Json -Depth 5 -Compress
$secret = @{
    apiVersion = "v1"
    kind       = "Secret"
    type       = "kubernetes.io/dockerconfigjson"
    metadata   = @{ name = "ecr"; namespace = "default" }
    data       = @{ ".dockerconfigjson" = [Convert]::ToBase64String([System.Text.Encoding]::UTF8.GetBytes($dockerConfig)) }
} | ConvertTo-Json -Depth 5
# Piped through stdin, so the password never appears on a command line or on disk.
$secret | & kubectl --kubeconfig $kubeconfig apply -f -
Assert-LastExit "kubectl apply (ECR secret)"

# ---------- Helm values ----------
$values = [ordered]@{
    imagePullSecrets = @(@{ name = "ecr" })
    backend          = [ordered]@{
        image        = [ordered]@{ repository = $backendRepo; tag = "k8s-$Tag" }
        replicaCount = 1
        persistence  = @{ enabled = $false }
        config       = [ordered]@{
            STORAGE_BACKEND       = "aws"
            AUTH_MODE             = "cognito"
            AWS_REGION            = $Region
            S3_BUCKET             = $tf.files_bucket_name.value
            DYNAMODB_TABLE        = $tf.table_name.value
            SNS_TOPIC_ARN         = $tf.downloads_topic_arn.value
            COGNITO_USER_POOL_ID  = $tf.cognito_user_pool_id.value
            COGNITO_APP_CLIENT_ID = $tf.cognito_client_id.value
        }
    }
    frontend         = [ordered]@{
        image  = [ordered]@{ repository = $frontendRepo; tag = $Tag }
        config = [ordered]@{
            apiBaseUrl      = ""
            authMode        = "cognito"
            cognitoDomain   = $tf.cognito_domain_url.value
            cognitoClientId = $tf.cognito_client_id.value
            redirectUri     = "http://localhost:3000/"
        }
    }
    ingress          = [ordered]@{ enabled = $true; className = "traefik" }
    autoscaling      = @{ enabled = $false }
}
# JSON is valid YAML, so Helm reads this file as a normal values file.
$valuesFile = Join-Path $env:TEMP "cloudvault-k3s-values.yaml"
[System.IO.File]::WriteAllText($valuesFile, ($values | ConvertTo-Json -Depth 10), $Utf8NoBom)

# ---------- Install or upgrade ----------
Write-Host "Running helm upgrade --install..."
& helm --kubeconfig $kubeconfig upgrade --install cloudvault (Join-Path $RepoRoot "k8s/helm/cloudvault") `
    --namespace default -f $valuesFile --wait --timeout 5m
Assert-LastExit "helm upgrade --install"

& kubectl --kubeconfig $kubeconfig get pods,ingress

Write-Host ""
Write-Host "Deployed. To open the app, run this in a terminal and keep it open:" -ForegroundColor Green
Write-Host "  aws ssm start-session --region $Region --target $instanceId --document-name AWS-StartPortForwardingSession --parameters portNumber=80,localPortNumber=3000" -ForegroundColor Cyan
Write-Host "Then browse to http://localhost:3000"
Write-Host "The ECR pull secret expires in 12 hours; run this script again to refresh it."
