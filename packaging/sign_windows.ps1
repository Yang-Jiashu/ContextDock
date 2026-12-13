# Invoked only on an ephemeral Windows runner with a complete signing configuration.
param([Parameter(Mandatory=$true)][string]$Binary)
$ErrorActionPreference = 'Stop'
$cert = $null
$store = $null
try {
    $bytes = [Convert]::FromBase64String($env:CD_WINDOWS_PFX_B64)
    $password = ConvertTo-SecureString $env:CD_WINDOWS_PFX_PASSWORD -AsPlainText -Force
    Remove-Item Env:CD_WINDOWS_PFX_PASSWORD, Env:CD_WINDOWS_PFX_B64
    $flags = [Security.Cryptography.X509Certificates.X509KeyStorageFlags]::UserKeySet
    $cert = [Security.Cryptography.X509Certificates.X509Certificate2]::new($bytes, $password, $flags)
    if (-not $cert.HasPrivateKey) { throw 'No signing key' }
    $store = [Security.Cryptography.X509Certificates.X509Store]::new('My', 'CurrentUser')
    $store.Open('ReadWrite')
    if ($store.Certificates.Find('FindByThumbprint', $cert.Thumbprint, $false).Count) {
        throw 'Existing signing identity in runner store'
    }
    $store.Add($cert)
    try {
        $tools = Get-ChildItem "${env:ProgramFiles(x86)}\Windows Kits\10\bin\10.*\x64\signtool.exe" |
            Sort-Object { [version]$_.Directory.Parent.Name } -Descending
        $tool = ($tools | Select-Object -First 1).FullName
        if (-not $tool) { throw 'Windows SDK required' }
        & $tool sign /fd SHA256 /sha1 $cert.Thumbprint /tr http://timestamp.digicert.com /td SHA256 $Binary
        if ($LASTEXITCODE -ne 0) { throw 'Signing failed' }
        & $tool verify /pa /all /tw $Binary
        if ($LASTEXITCODE -ne 0) { throw 'Signature validation failed' }
        $status = Get-AuthenticodeSignature -LiteralPath $Binary
        if ($status.Status -ne 'Valid' -or -not $status.TimeStamperCertificate -or
            $status.SignerCertificate.Thumbprint -ne $cert.Thumbprint) {
            throw 'Publisher or timestamp mismatch'
        }
    } finally {
        $store.Remove($cert)
    }
} finally {
    if ($store) { $store.Dispose() }
    if ($cert) { $cert.Dispose() }
    if ($password) { $password.Dispose() }
}
