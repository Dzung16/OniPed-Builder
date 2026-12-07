# Run Git without treating its stderr progress messages as PowerShell errors.
function Invoke-PedGit {
    param([Parameter(Mandatory=$true)][string[]]$GitArgs)
    $git = (Get-Command git.exe -ErrorAction Stop).Source
    $id = [Guid]::NewGuid().ToString('N')
    $stdout = Join-Path $env:TEMP "ped-git-$id.out"
    $stderr = Join-Path $env:TEMP "ped-git-$id.err"
    # All call-site arguments are literal flags, URLs, refs, or Windows paths.
    $quoted = @($GitArgs | ForEach-Object { '"' + $_ + '"' })
    try {
        $p = Start-Process -FilePath $git -ArgumentList $quoted -WorkingDirectory (Get-Location).Path -RedirectStandardOutput $stdout -RedirectStandardError $stderr -NoNewWindow -Wait -PassThru
        if (Test-Path $stdout) { Get-Content -LiteralPath $stdout | ForEach-Object { Write-Host $_ } }
        if (Test-Path $stderr) { Get-Content -LiteralPath $stderr | ForEach-Object { Write-Host $_ } }
        if ($p.ExitCode -ne 0) { throw "Git failed (exit $($p.ExitCode)): $($GitArgs -join ' ')" }
    } finally {
        Remove-Item -LiteralPath $stdout,$stderr -Force -ErrorAction SilentlyContinue
    }
}
