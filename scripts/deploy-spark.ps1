param([string]$Revision = "origin/master", [string]$Spark = "spark")
$ErrorActionPreference = "Stop"
$repo = Split-Path $PSScriptRoot -Parent
git -C $repo fetch origin master
if ($LASTEXITCODE) { throw "Fetch failed" }
$sha = git -C $repo rev-parse $Revision
if ($LASTEXITCODE) { throw "Invalid revision" }
$bundle = Join-Path $env:TEMP ("comic-workflow-" + [Guid]::NewGuid().ToString() + ".bundle")
try {
    git -C $repo bundle create $bundle master refs/remotes/origin/master
    if ($LASTEXITCODE) { throw "Bundle creation failed" }
    scp $bundle "${Spark}:/home/admin/projects/comic-generation-workflow-update.bundle"
    if ($LASTEXITCODE) { throw "Transfer failed" }
    ssh $Spark "bash /home/admin/projects/comic_generation_workflow/scripts/apply-bundle.sh $sha"
    if ($LASTEXITCODE) { throw "Deployment failed" }
} finally { Remove-Item -LiteralPath $bundle -ErrorAction SilentlyContinue }
