param(
    [Parameter(Mandatory)][string]$KeyFile,
    [Parameter(Mandatory)][string]$Notes
)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot
$config = Get-Content -Raw -LiteralPath "$root/src-tauri/tauri.conf.json" | ConvertFrom-Json
$version = $config.version
$folder = "$root/src-tauri/target/release/bundle/nsis"
$setup = "$folder/Deadlock Counterbuy_$($version)_x64-setup.exe"
$name = "Deadlock.Counterbuy_$($version)_x64-setup.exe"
if (!(Test-Path -LiteralPath $setup -PathType Leaf)) { throw "Build the Windows setup first." }
$secure = (Get-Content -LiteralPath $KeyFile -Raw).Trim() | ConvertTo-SecureString
$cargo = Join-Path $env:USERPROFILE '.cargo\bin\cargo.exe'
try {
    $env:TAURI_SIGNING_PRIVATE_KEY = [Net.NetworkCredential]::new('', $secure).Password.Trim()
    $env:TAURI_SIGNING_PRIVATE_KEY_PASSWORD = ''
    & $cargo tauri signer sign --app-version $version $setup
    if ($LASTEXITCODE) { throw "Update signing failed." }
} finally {
    Remove-Item Env:TAURI_SIGNING_PRIVATE_KEY,Env:TAURI_SIGNING_PRIVATE_KEY_PASSWORD -ErrorAction SilentlyContinue
    $secure.Dispose()
}
$manifest = @{
    version = $version
    notes = $Notes
    pub_date = [DateTime]::UtcNow.ToString('yyyy-MM-ddTHH:mm:ssZ')
    platforms = @{
        'windows-x86_64' = @{
            signature = (Get-Content -LiteralPath "$setup.sig" -Raw).Trim()
            url = "https://github.com/kaero77/deadlock-counterbuy/releases/download/v$version/$name"
        }
    }
}
[IO.File]::WriteAllText("$folder/latest.json", ($manifest | ConvertTo-Json -Depth 5))
